"""
Dropbox VFS driver backed by official dropbox SDK.
"""

from __future__ import annotations

import logging
import os
import posixpath
import threading
import time
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

try:
    import dropbox
    from dropbox.files import (
        FileMetadata,
        FolderMetadata,
        WriteMode,
        CommitInfo,
        UploadSessionCursor,
    )
    from dropbox.exceptions import RateLimitError, ApiError
    HAS_DROPBOX = True
except ImportError:
    HAS_DROPBOX = False
    FileMetadata = Any  # type: ignore[misc,assignment]
    FolderMetadata = Any  # type: ignore[misc,assignment]

from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL
from atbcmder.vfs.cloud_auth import (
    CloudAuthManager,
    DEFAULT_DROPBOX_APP_KEY,
    DEFAULT_DROPBOX_APP_SECRET,
    VFSAuthExpiredError,
    get_client_credentials,
    is_placeholder_credential,
)
from atbcmder.core.i18n import tr


CHUNK_SIZE = 8 * 1024 * 1024  # 8MB chunk for session uploads
LARGE_FILE_THRESHOLD = 150 * 1024 * 1024  # 150MB Dropbox threshold


class DropboxVFS(BaseNetworkVFS):
    """Dropbox VFS driver with cursor pagination and chunked upload sessions."""

    def __init__(
        self,
        url: VFSURL,
        password: str = "",
        custom_client_id: str = "",
        custom_client_secret: str = "",
    ) -> None:
        super().__init__(url, password)
        cid = (custom_client_id or "").strip()
        sec = (custom_client_secret or "").strip()

        if not cid or is_placeholder_credential(cid):
            # Check ConnectionManager for saved credentials matching this user
            try:
                from atbcmder.vfs.connection_manager import ConnectionManager
                cm = ConnectionManager()
                for conn in cm.list_connections():
                    if conn.scheme == "dropbox" and (conn.user == url.user or not conn.user or not url.user):
                        if conn.custom_client_id and not is_placeholder_credential(conn.custom_client_id):
                            cid = conn.custom_client_id.strip()
                            sec = conn.custom_client_secret.strip()
                            break
            except Exception:
                pass

        if not cid or is_placeholder_credential(cid):
            cid, sec = get_client_credentials("dropbox", cid, sec)

        self._app_key = cid or DEFAULT_DROPBOX_APP_KEY
        self._app_secret = sec or DEFAULT_DROPBOX_APP_SECRET
        self._client: Any = None
        self._lock = threading.RLock()


    def connect(self) -> bool:
        with self._lock:
            if not HAS_DROPBOX:
                self.last_error = tr(
                    "dropbox package is required for Dropbox VFS. "
                    "Install with: pip install dropbox"
                )
                return False

            auth = CloudAuthManager()
            token = auth.load_tokens("dropbox", self._url.user)
            if not token:
                self.last_error = tr(
                    "No authorization token found for %s. Please authenticate in Network Connection Manager."
                ) % (self._url.user or "account")
                return False

            try:
                self._client = dropbox.Dropbox(
                    oauth2_refresh_token=token,
                    app_key=self._app_key,
                    app_secret=self._app_secret,
                )
                self._connected = True
                return True
            except Exception as ex:
                self.last_error = str(ex)
                return False

    def close(self) -> None:
        with self._lock:
            self._connected = False
            self._client = None

    def invalidate_cache(self, path: Optional[str] = None) -> None:
        """Invalidate any cached state for path or entire Dropbox VFS."""
        with self._lock:
            pass

    # --- Path Normalization ---------------------------------------------------

    def _normalize_path(self, path: str) -> str:
        """Dropbox API v2 expects root as empty string '', subfolders as '/path'."""
        p = path.strip()
        if not p or p == "/":
            return ""
        if not p.startswith("/"):
            p = "/" + p
        return p.rstrip("/")

    # --- Directory Listing & Stat --------------------------------------------

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._client:
                self.last_error = tr("Dropbox is not connected")
                return []

            dbx_path = self._normalize_path(path)
            entries: list[RemoteEntry] = []

            try:
                res = self._retry(lambda: self._client.files_list_folder(dbx_path))
                while True:
                    for item in res.entries:
                        is_dir = isinstance(item, FolderMetadata) or type(item).__name__ == "FolderMetadata"
                        size = getattr(item, "size", -1) if not is_dir else -1

                        mtime = 0.0
                        client_modified = getattr(item, "client_modified", None)
                        if client_modified:
                            try:
                                mtime = client_modified.timestamp()
                            except Exception:
                                mtime = 0.0

                        item_path = getattr(item, "path_display", "") or posixpath.join(path or "/", item.name)

                        entries.append(
                            RemoteEntry(
                                name=item.name,
                                path=item_path,
                                is_dir=is_dir,
                                size=size,
                                mtime=mtime,
                            )
                        )

                    if getattr(res, "has_more", False):
                        res = self._retry(lambda r=res: self._client.files_list_folder_continue(r.cursor))
                    else:
                        break

                return entries

            except Exception as ex:
                self.last_error = str(ex)
                logger.error("DropboxVFS.listdir(%r) failed: %s", path, ex)
                return []

    def stat(self, path: str) -> Optional[RemoteEntry]:
        with self._lock:
            if not self._connected or not self._client:
                return None

            dbx_path = self._normalize_path(path)
            if dbx_path == "":
                return RemoteEntry(name="/", path="/", is_dir=True)

            try:
                meta = self._client.files_get_metadata(dbx_path)
                is_dir = isinstance(meta, FolderMetadata) or type(meta).__name__ == "FolderMetadata"
                size = getattr(meta, "size", -1) if not is_dir else -1
                mtime = 0.0
                client_modified = getattr(meta, "client_modified", None)
                if client_modified:
                    try:
                        mtime = client_modified.timestamp()
                    except Exception:
                        pass

                return RemoteEntry(
                    name=meta.name,
                    path=getattr(meta, "path_display", dbx_path),
                    is_dir=is_dir,
                    size=size,
                    mtime=mtime,
                )
            except Exception as ex:
                self.last_error = str(ex)
                return None

    # --- File Transfer --------------------------------------------------------

    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        with self._lock:
            if not self._connected or not self._client:
                return False

            dbx_path = self._normalize_path(remote_path)
            try:
                os.makedirs(os.path.dirname(os.path.abspath(local_path)), exist_ok=True)
                self._client.files_download_to_file(local_path, dbx_path)
                if progress_callback:
                    size = os.path.getsize(local_path)
                    progress_callback(size, size)
                return True
            except Exception as ex:
                self.last_error = str(ex)
                return False

    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        with self._lock:
            if not self._connected or not self._client:
                return False

            dbx_path = self._normalize_path(remote_path)
            total_size = os.path.getsize(local_path)

            try:
                with open(local_path, "rb") as f:
                    if total_size <= LARGE_FILE_THRESHOLD:
                        # Single-shot upload for small files
                        data = f.read()
                        mode = WriteMode.overwrite if HAS_DROPBOX else None
                        if mode:
                            self._client.files_upload(data, dbx_path, mode=mode)
                        else:
                            self._client.files_upload(data, dbx_path)
                        if progress_callback:
                            progress_callback(total_size, total_size)
                        return True
                    else:
                        # Multi-chunk session upload for large files
                        session_start = self._client.files_upload_session_start(f.read(CHUNK_SIZE))
                        cursor = UploadSessionCursor(session_id=session_start.session_id, offset=f.tell())
                        commit = CommitInfo(path=dbx_path, mode=WriteMode.overwrite)

                        while f.tell() < total_size:
                            if progress_callback:
                                progress_callback(f.tell(), total_size)

                            if (total_size - f.tell()) <= CHUNK_SIZE:
                                self._client.files_upload_session_finish(f.read(CHUNK_SIZE), cursor, commit)
                            else:
                                self._client.files_upload_session_append_v2(f.read(CHUNK_SIZE), cursor)
                                cursor.offset = f.tell()

                        if progress_callback:
                            progress_callback(total_size, total_size)
                        return True

            except Exception as ex:
                self.last_error = str(ex)
                return False

    # --- File & Folder Operations --------------------------------------------

    def mkdir(self, path: str) -> bool:
        with self._lock:
            if not self._connected or not self._client:
                return False

            dbx_path = self._normalize_path(path)
            try:
                self._client.files_create_folder_v2(dbx_path)
                return True
            except Exception as ex:
                self.last_error = str(ex)
                return False

    def remove(self, path: str) -> bool:
        with self._lock:
            if not self._connected or not self._client:
                return False

            dbx_path = self._normalize_path(path)
            try:
                self._client.files_delete_v2(dbx_path)
                return True
            except Exception as ex:
                self.last_error = str(ex)
                return False

    def rmdir(self, path: str) -> bool:
        return self.remove(path)

    def rename(self, old_path: str, new_path: str) -> bool:
        with self._lock:
            if not self._connected or not self._client:
                return False

            old_norm = self._normalize_path(old_path)
            new_norm = self._normalize_path(new_path)
            try:
                self._client.files_move_v2(old_norm, new_norm)
                return True
            except Exception as ex:
                self.last_error = str(ex)
                return False
