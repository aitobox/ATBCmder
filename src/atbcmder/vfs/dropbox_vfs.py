"""
Dropbox VFS driver backed by official dropbox SDK.
"""

from __future__ import annotations

import contextlib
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
    from dropbox.exceptions import RateLimitError, ApiError  # noqa: F401 - availability probe
    HAS_DROPBOX = True
except ImportError:
    HAS_DROPBOX = False
    FileMetadata = Any  # type: ignore[misc,assignment]
    FolderMetadata = Any  # type: ignore[misc,assignment]

from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.vfs.cloud_auth import (
    CloudAuthManager,
    DEFAULT_DROPBOX_APP_KEY,
    DEFAULT_DROPBOX_APP_SECRET,
    VFSAuthExpiredError,
    get_client_credentials,
    is_placeholder_credential,
)
from atbcmder.core.i18n import safe_tr, tr


CHUNK_SIZE = 8 * 1024 * 1024  # 8MB chunk for session uploads
LARGE_FILE_THRESHOLD = CHUNK_SIZE  # larger files stream through an upload session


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
                url_user_norm = (url.user or "").strip().lower()
                for conn in cm.list_connections():
                    conn_user_norm = (conn.user or "").strip().lower()
                    if (conn.scheme or "").lower() == "dropbox" and (
                        conn_user_norm == url_user_norm or not conn_user_norm or not url_user_norm
                    ):
                        saved_cid, saved_sec = cm.get_client_credentials(conn.label)
                        if not saved_cid:
                            saved_cid = getattr(conn, "custom_client_id", "")
                        if not saved_sec:
                            saved_sec = getattr(conn, "custom_client_secret", "")
                        if saved_cid and not is_placeholder_credential(saved_cid):
                            cid = saved_cid.strip()
                            sec = saved_sec.strip()
                            break
            except Exception:  # fall back to the bundled app credentials
                logger.debug("Could not look up saved Dropbox connection", exc_info=True)

        if not cid or is_placeholder_credential(cid):
            cid, sec = get_client_credentials("dropbox", cid, sec)

        if cid and not is_placeholder_credential(cid):
            self._app_key = cid
            self._app_secret = "" if is_placeholder_credential(sec) else sec
        else:
            self._app_key = DEFAULT_DROPBOX_APP_KEY
            self._app_secret = DEFAULT_DROPBOX_APP_SECRET

        self._client: Any = None
        self._lock = threading.RLock()
        self._storage_quota: tuple[int, int, int] = (0, 0, 0)
        self._storage_quota_time: float = 0.0

    def connect(self) -> bool:
        with self._lock:
            self.close()
            self.last_error = ""
            if not HAS_DROPBOX:
                self.last_error = tr(
                    "Dropbox support is unavailable in this installation. "
                    "Please update or reinstall ATBCmder."
                )
                return False

            auth = CloudAuthManager()
            token = auth.load_tokens("dropbox", self._url.user)
            if not token:
                self.last_error = safe_tr(
                    "No authorization token found for %s. Please authenticate in Network Connection Manager.",
                    self._url.user or "account",
                )
                return False

            try:
                client = dropbox.Dropbox(
                    oauth2_refresh_token=token,
                    app_key=self._app_key,
                    app_secret=self._app_secret or None,
                )
                self._client = client
                # Eagerly probe to detect revoked/expired tokens at connect time
                probe_success = False
                last_probe_err: Optional[Exception] = None
                for attempt in range(self.MAX_RETRIES):
                    try:
                        self._update_storage_quota(client)
                        probe_success = True
                        break
                    except Exception as probe_ex:
                        err_msg = str(probe_ex)
                        if (
                            "invalid_grant" in err_msg
                            or "expired_access_token" in err_msg
                            or "invalid_access_token" in err_msg
                            or "AuthError" in type(probe_ex).__name__
                        ):
                            raise VFSAuthExpiredError(
                                safe_tr(
                                    "Dropbox token has expired or been revoked for %s. "
                                    "Please re-authorize in Network Connection Manager.",
                                    self._url.user,
                                )
                            ) from probe_ex
                        last_probe_err = probe_ex
                        if attempt < self.MAX_RETRIES - 1:
                            time.sleep(0.5)

                if not probe_success and last_probe_err:
                    raise last_probe_err

                self._connected = True
                return True
            except VFSAuthExpiredError:
                self.close()
                raise
            except Exception as ex:
                self.close()
                self.last_error = str(ex)
                return False

    def close(self) -> None:
        with self._lock:
            self._connected = False
            self._client = None
            self._storage_quota = (0, 0, 0)
            self._storage_quota_time = 0.0

    def invalidate_cache(self, path: Optional[str] = None) -> None:
        """Invalidate any cached state for path or entire Dropbox VFS."""
        with self._lock:
            self._storage_quota = (0, 0, 0)
            self._storage_quota_time = 0.0

    # --- Storage Quota --------------------------------------------------------

    def _update_storage_quota(self, client: Any = None) -> tuple[int, int, int]:
        """Fetch space usage from Dropbox API and cache quota."""
        if client is None:
            with self._lock:
                client = self._client
        if not client:
            with self._lock:
                return self._storage_quota
        try:
            space = client.users_get_space_usage()
            used_raw = getattr(space, "used", 0)
            try:
                used = int(used_raw) if used_raw is not None else 0
            except (ValueError, TypeError):
                used = 0

            allocation = getattr(space, "allocation", None)
            total = 0
            if allocation:
                if hasattr(allocation, "is_individual") and allocation.is_individual():
                    alloc_obj = allocation.get_individual()
                    total_raw = getattr(alloc_obj, "allocated", 0)
                    try:
                        total = int(total_raw) if total_raw is not None else 0
                    except (ValueError, TypeError):
                        total = 0
                elif hasattr(allocation, "is_team") and allocation.is_team():
                    alloc_obj = allocation.get_team()
                    total_raw = getattr(alloc_obj, "allocated", 0)
                    try:
                        total = int(total_raw) if total_raw is not None else 0
                    except (ValueError, TypeError):
                        total = 0
                elif hasattr(allocation, "allocated"):
                    try:
                        total = int(allocation.allocated)
                    except (ValueError, TypeError):
                        total = 0
            free = max(0, total - used) if total > 0 else 0
            with self._lock:
                if self._client is client:
                    self._storage_quota = (total, used, free)
                    self._storage_quota_time = time.time()
                return self._storage_quota
        except Exception as ex:  # quota is informational; the panel shows it as unknown
            logger.debug("DropboxVFS.get_disk_usage failed: %s", ex)
        with self._lock:
            return self._storage_quota

    def get_disk_usage(self, path: str = "") -> tuple[int, int, int]:
        """Return (total, used, free) in bytes from Dropbox storage quota."""
        with self._lock:
            if (self._storage_quota[0] > 0 or self._storage_quota[1] > 0) and (
                time.time() - self._storage_quota_time < 30.0
            ):
                return self._storage_quota
            if not self._connected or not self._client:
                return self._storage_quota
            client = self._client
        return self._update_storage_quota(client)

    # --- Path Normalization ---------------------------------------------------

    def _normalize_path(self, path: str) -> str:
        """Dropbox API v2 expects root as empty string '', subfolders as '/path'."""
        import re
        p = re.sub(r"/+", "/", path.strip())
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
            client = self._client
            quota_stale = (time.time() - self._storage_quota_time > 120)

        dbx_path = self._normalize_path(path)
        norm_dir = dbx_path or "/"
        entries: list[RemoteEntry] = []

        try:
            if quota_stale:
                try:
                    self._update_storage_quota(client)
                except Exception:  # quota is informational; listing continues
                    logger.debug("Dropbox storage quota refresh failed", exc_info=True)

            res = self._retry(lambda: client.files_list_folder(dbx_path))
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

                    item_path = getattr(item, "path_display", "") or posixpath.join(norm_dir, item.name)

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
                    res = self._retry(lambda r=res: client.files_list_folder_continue(r.cursor))
                else:
                    break

            return entries

        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            logger.error("DropboxVFS.listdir(%r) failed: %s", path, ex)
            return []

    def stat(self, path: str) -> Optional[RemoteEntry]:
        with self._lock:
            if not self._connected or not self._client:
                return None
            client = self._client

        dbx_path = self._normalize_path(path)
        if dbx_path == "":
            return RemoteEntry(name="/", path="/", is_dir=True)

        try:
            meta = client.files_get_metadata(dbx_path)
            is_dir = isinstance(meta, FolderMetadata) or type(meta).__name__ == "FolderMetadata"
            size = getattr(meta, "size", -1) if not is_dir else -1
            mtime = 0.0
            client_modified = getattr(meta, "client_modified", None)
            if client_modified:
                try:
                    mtime = client_modified.timestamp()
                except Exception as exc:
                    logger.debug("Dropbox mtime parse skipped: %s", exc)  # mtime is optional metadata

            return RemoteEntry(
                name=meta.name,
                path=getattr(meta, "path_display", dbx_path),
                is_dir=is_dir,
                size=size,
                mtime=mtime,
            )
        except Exception as ex:
            err_str = str(ex).lower()
            if "not_found" in err_str or "path_lookup/not_found" in err_str:
                return None
            with self._lock:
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
            self.last_error = ""
            if not self._connected or not self._client:
                self.last_error = tr("Dropbox is not connected")
                return False
            client = self._client

        dbx_path = self._normalize_path(remote_path)
        try:
            os.makedirs(os.path.dirname(os.path.abspath(local_path)), exist_ok=True)
            md, resp = client.files_download(dbx_path)
            total_size = getattr(md, "size", 0) or 0
            downloaded = 0
            with contextlib.closing(resp):
                with open(local_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if progress_callback:
                                progress_callback(downloaded, total_size or downloaded)
            if progress_callback and (total_size == 0 or downloaded == 0):
                progress_callback(total_size, total_size)
            return True
        except VFSTransferCancelledError:
            with self._lock:
                self.last_error = "Cancelled"
            if os.path.exists(local_path):
                try:
                    os.unlink(local_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            return False
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            if os.path.exists(local_path):
                try:
                    os.unlink(local_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            return False

    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._client:
                self.last_error = tr("Dropbox is not connected")
                return False
            client = self._client

        dbx_path = self._normalize_path(remote_path)
        if not dbx_path:
            with self._lock:
                self.last_error = tr("Cannot upload to root as a file")
            return False
        total_size = os.path.getsize(local_path)

        try:
            with open(local_path, "rb") as f:
                if total_size <= LARGE_FILE_THRESHOLD:
                    # Single-shot upload for small files
                    data = f.read()
                    mode = WriteMode.overwrite if HAS_DROPBOX else None
                    if mode:
                        client.files_upload(data, dbx_path, mode=mode)
                    else:
                        client.files_upload(data, dbx_path)
                    if progress_callback:
                        progress_callback(total_size, total_size)
                else:
                    # Multi-chunk session upload for large files
                    first_chunk = f.read(CHUNK_SIZE)
                    session_start = client.files_upload_session_start(first_chunk)
                    cursor = UploadSessionCursor(
                        session_id=session_start.session_id,
                        offset=len(first_chunk),
                    )
                    commit = CommitInfo(path=dbx_path, mode=WriteMode.overwrite)
                    if progress_callback:
                        progress_callback(cursor.offset, max(total_size, cursor.offset))

                    chunk = f.read(CHUNK_SIZE)
                    if not chunk:
                        client.files_upload_session_finish(b"", cursor, commit)
                    else:
                        while chunk:
                            next_chunk = f.read(CHUNK_SIZE)
                            if not next_chunk:
                                client.files_upload_session_finish(chunk, cursor, commit)
                                cursor.offset += len(chunk)
                                if progress_callback:
                                    progress_callback(
                                        cursor.offset, max(total_size, cursor.offset)
                                    )
                                break
                            client.files_upload_session_append_v2(chunk, cursor)
                            cursor.offset += len(chunk)
                            if progress_callback:
                                progress_callback(
                                    cursor.offset, max(total_size, cursor.offset)
                                )
                            chunk = next_chunk

            with self._lock:
                if self._connected and self._client is client:
                    self._storage_quota_time = 0.0  # Force quota refresh
            return True

        except VFSTransferCancelledError:
            with self._lock:
                self.last_error = "Cancelled"
            return False
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            return False

    # --- File & Folder Operations --------------------------------------------

    def mkdir(self, path: str) -> bool:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._client:
                self.last_error = tr("Dropbox is not connected")
                return False
            client = self._client

        dbx_path = self._normalize_path(path)
        if dbx_path == "":
            return True
        try:
            client.files_create_folder_v2(dbx_path)
            return True
        except Exception as ex:
            if "conflict" in str(ex).lower():
                return True
            with self._lock:
                self.last_error = str(ex)
            return False

    def makedirs(self, path: str, exist_ok: bool = True) -> bool:
        """Recursively create folders in Dropbox."""
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._client:
                self.last_error = tr("Dropbox is not connected")
                return False

        dbx_path = self._normalize_path(path)
        if dbx_path == "":
            return True

        parts = [p for p in dbx_path.split("/") if p]
        curr = ""
        for part in parts:
            curr = f"{curr}/{part}"
            st = self.stat(curr)
            if st:
                if not st.is_dir:
                    with self._lock:
                        self.last_error = safe_tr("Path exists and is not a directory: %s", curr)
                    return False
            else:
                if not self.mkdir(curr):
                    st_after = self.stat(curr)
                    if st_after and st_after.is_dir:
                        continue
                    return False
        return True

    def remove(self, path: str) -> bool:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._client:
                self.last_error = tr("Dropbox is not connected")
                return False
            client = self._client

        dbx_path = self._normalize_path(path)
        if not dbx_path:
            with self._lock:
                self.last_error = tr("Cannot remove root directory")
            return False
        try:
            client.files_delete_v2(dbx_path)
            with self._lock:
                if self._connected and self._client is client:
                    self._storage_quota_time = 0.0  # Force quota refresh
            return True
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            return False

    def rmdir(self, path: str) -> bool:
        """Remove an empty directory; the API delete is recursive, so check first."""
        dbx_path = self._normalize_path(path)
        if not dbx_path:
            with self._lock:
                self.last_error = tr("Cannot remove root directory")
            return False
        if not self._require_empty_dir(path):
            return False
        return self.remove(path)

    def rename(self, old_path: str, new_path: str) -> bool:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._client:
                self.last_error = tr("Dropbox is not connected")
                return False
            client = self._client

        old_norm = self._normalize_path(old_path)
        new_norm = self._normalize_path(new_path)
        if not old_norm or not new_norm:
            with self._lock:
                self.last_error = tr("Cannot rename root directory")
            return False
        try:
            client.files_move_v2(old_norm, new_norm)
            return True
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            return False
