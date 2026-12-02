"""
Google Drive VFS driver backed by google-api-python-client.
"""

from __future__ import annotations

import contextlib
import logging
import os
import posixpath
import threading
import time
from collections import OrderedDict
from itertools import islice
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

try:
    import google_auth_httplib2
    import httplib2
    from googleapiclient.discovery import build
    from googleapiclient.errors import UnknownApiNameOrVersion
    from googleapiclient.http import MediaIoBaseDownload, MediaFileUpload
    from google.oauth2.credentials import Credentials
    HAS_GOOGLE_API = True
except ImportError:
    google_auth_httplib2 = None  # type: ignore[assignment]
    httplib2 = None  # type: ignore[assignment]
    HAS_GOOGLE_API = False

from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.vfs.remote_names import sanitize_display_name
from atbcmder.vfs.cloud_auth import (
    CloudAuthManager,
    DEFAULT_GDRIVE_CLIENT_ID,
    DEFAULT_GDRIVE_CLIENT_SECRET,
    VFSAuthExpiredError,
    get_client_credentials,
    is_placeholder_credential,
)
from atbcmder.core.i18n import safe_tr, tr


# Export formats for Google Cloud Docs
DOCS_EXPORT_MAP = {
    "application/vnd.google-apps.document": {
        "ext": ".docx",
        "mime": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    },
    "application/vnd.google-apps.spreadsheet": {
        "ext": ".xlsx",
        "mime": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    },
    "application/vnd.google-apps.presentation": {
        "ext": ".pptx",
        "mime": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    },
    "application/vnd.google-apps.drawing": {
        "ext": ".png",
        "mime": "image/png",
    },
}


def _parse_iso_time(iso_str: str) -> float:
    """Parse ISO-8601 string into unix timestamp float.

    Returns 0.0 (epoch) on any parse failure so files with unparseable
    dates sort to the beginning rather than appearing "just modified".
    """
    if not iso_str:
        return 0.0
    try:
        from datetime import datetime, timezone
        clean_str = iso_str.rstrip("Z")
        dt = datetime.fromisoformat(clean_str).replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (ValueError, TypeError, AttributeError):  # missing or malformed timestamp
        return 0.0


# Upper bounds for GDriveVFS's metadata caches while browsing large drives.
_PATH_CACHE_MAX = 4096
_META_CACHE_MAX = 4096
_DIR_ENTRIES_CACHE_MAX = 256
_ROOT_PATH_KEYS = ("/", "")


def _root_path_cache() -> OrderedDict[str, str]:
    """A fresh path->id cache holding only the pinned root aliases."""
    return OrderedDict((key, "root") for key in _ROOT_PATH_KEYS)


def _trim_lru(cache: OrderedDict, limit: int, pinned: tuple[str, ...] = ()) -> None:
    """Drop the oldest unpinned entries until *cache* holds at most *limit* items."""
    excess = len(cache) - limit
    if excess <= 0:
        return
    for key in list(islice((k for k in cache if k not in pinned), excess)):
        del cache[key]


class GDriveVFS(BaseNetworkVFS):
    """Google Drive VFS driver with bidirectional PathCache and Google Docs export."""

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
                    if (conn.scheme or "").lower() == "gdrive" and (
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
            except Exception:  # fall back to the bundled client credentials
                logger.debug("Could not look up saved Google Drive connection", exc_info=True)

        if not cid or is_placeholder_credential(cid):
            cid, sec = get_client_credentials("gdrive", cid, sec)

        if cid and not is_placeholder_credential(cid):
            self._client_id = cid
            self._client_secret = "" if is_placeholder_credential(sec) else sec
        else:
            self._client_id = DEFAULT_GDRIVE_CLIENT_ID
            self._client_secret = DEFAULT_GDRIVE_CLIENT_SECRET

        self._service: Any = None
        self._creds: Any = None
        self._thread_local = threading.local()
        # Bounded LRU caches (see the _*_CACHE_MAX limits); "/" and "" stay pinned.
        self._path_cache: OrderedDict[str, str] = _root_path_cache()
        self._meta_cache: OrderedDict[str, dict] = OrderedDict()
        self._dir_entries_cache: OrderedDict[str, list[RemoteEntry]] = OrderedDict()
        self._storage_quota: tuple[int, int, int] = (0, 0, 0)
        self._storage_quota_time: float = 0.0
        self._lock = threading.RLock()

    def _get_thread_http(self, service: Any) -> Any:
        """Return a thread-local AuthorizedHttp when using real googleapiclient objects."""
        if (
            not HAS_GOOGLE_API
            or google_auth_httplib2 is None
            or httplib2 is None
            or self._creds is None
        ):
            return None
        if not isinstance(getattr(service, "_http", None), google_auth_httplib2.AuthorizedHttp):
            return None
        http = getattr(self._thread_local, "http", None)
        creds = getattr(self._thread_local, "creds", None)
        if http is None or creds is not self._creds:
            http = google_auth_httplib2.AuthorizedHttp(
                self._creds, http=httplib2.Http(timeout=self.READ_TIMEOUT)
            )
            self._thread_local.http = http
            self._thread_local.creds = self._creds
        return http

    def _execute_request(self, request: Any, service: Any) -> Any:
        """Execute a Google API HttpRequest with thread-local transport when available."""
        http = self._get_thread_http(service)
        if http is not None:
            return request.execute(http=http)
        return request.execute()

    def _update_storage_quota_from_dict(self, quota: dict[str, Any]) -> None:
        if not quota:
            return
        limit_raw = quota.get("limit")
        usage_raw = quota.get("usage")
        try:
            limit = int(limit_raw) if limit_raw is not None else 0
        except (ValueError, TypeError):
            limit = 0
        try:
            usage = int(usage_raw) if usage_raw is not None else 0
        except (ValueError, TypeError):
            usage = 0
        free = max(0, limit - usage) if limit > 0 else 0
        self._storage_quota = (limit, usage, free)
        self._storage_quota_time = time.time()

    def get_disk_usage(self, path: str = "") -> tuple[int, int, int]:
        """Return (total, used, free) in bytes from Google Drive storage quota."""
        with self._lock:
            # If cached quota is fresh (< 30 seconds), return immediately without blocking UI
            if (self._storage_quota[0] > 0 or self._storage_quota[1] > 0) and (
                time.time() - self._storage_quota_time < 30.0
            ):
                return self._storage_quota
            if not self._connected or not self._service:
                return self._storage_quota
            service = self._service

        try:
            resp = self._execute_request(service.about().get(fields="storageQuota"), service)
            quota = resp.get("storageQuota", {})
            with self._lock:
                if self._connected and self._service is service:
                    self._update_storage_quota_from_dict(quota)
        except Exception as ex:  # quota is informational; the panel shows it as unknown
            logger.debug("GDriveVFS.get_disk_usage failed: %s", ex)

        with self._lock:
            return self._storage_quota

    def connect(self) -> bool:
        with self._lock:
            self.close()
            self.last_error = ""
            if not HAS_GOOGLE_API:
                self.last_error = tr(
                    "Google Drive support is unavailable in this installation. "
                    "Please update or reinstall ATBCmder."
                )
                return False

            auth = CloudAuthManager()
            token = auth.load_tokens("gdrive", self._url.user)
            if not token:
                self.last_error = safe_tr(
                    "No authorization token found for %s. Please authenticate in Network Connection Manager.",
                    self._url.user or "account",
                )
                return False

            try:
                creds = Credentials(
                    token=None,
                    refresh_token=token,
                    token_uri="https://oauth2.googleapis.com/token",
                    client_id=self._client_id,
                    client_secret=self._client_secret or None,
                )
                try:
                    service = build(
                        "drive", "v3", credentials=creds,
                        cache_discovery=False, static_discovery=True,
                    )
                except UnknownApiNameOrVersion:
                    # A packaged app may lack the SDK's discovery JSON data.
                    # Retry only that case; credential/configuration errors
                    # must not silently switch discovery modes.
                    try:
                        service = build(
                            "drive", "v3", credentials=creds,
                            cache_discovery=False, static_discovery=False,
                        )
                    except Exception as ex:
                        logger.warning("Google Drive online discovery failed (%s)", type(ex).__name__)
                        self.last_error = tr(
                            "Google Drive service information could not be loaded. "
                            "Check your network connection, or update or reinstall ATBCmder."
                        )
                        return False

                self._creds = creds
                self._service = service

                # Eagerly probe to detect revoked/expired tokens at connect time
                # rather than silently succeeding and failing on the first real call.
                probe_success = False
                last_probe_err: Optional[Exception] = None
                for attempt in range(self.MAX_RETRIES):
                    try:
                        resp = self._execute_request(
                            service.about().get(fields="user,storageQuota"), service
                        )
                        self._update_storage_quota_from_dict(resp.get("storageQuota", {}))
                        probe_success = True
                        break
                    except Exception as probe_ex:
                        err_msg = str(probe_ex)
                        if "invalid_grant" in err_msg or "Token has been expired" in err_msg or "401" in err_msg:
                            raise VFSAuthExpiredError(
                                safe_tr(
                                    "Google Drive token has expired or been revoked for %s. "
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
                logger.warning("Google Drive connection failed (%s)", type(ex).__name__)
                self.last_error = tr(
                    "Could not connect to Google Drive. "
                    "Please check your network connection and try again."
                )
                return False

    def close(self) -> None:
        with self._lock:
            self._connected = False
            service = self._service
            self._service = None
            self._creds = None
            self._path_cache = _root_path_cache()
            self._meta_cache.clear()
            self._dir_entries_cache.clear()
            self._storage_quota = (0, 0, 0)
            self._storage_quota_time = 0.0
        if service is not None:
            with contextlib.suppress(Exception):
                service.close()

    # --- Path Resolution & Caching -------------------------------------------

    def _normalize_path(self, path: str) -> str:
        import re
        p = re.sub(r"/+", "/", path.strip())
        if not p.startswith("/"):
            p = "/" + p
        norm = posixpath.normpath(p)
        return "/" if norm in ("//", "") else norm

    def _resolve_id(self, path: str) -> Optional[str]:
        """Resolve a virtual POSIX path to a Google Drive fileId."""
        norm = self._normalize_path(path)
        if norm == "/":
            return "root"
        with self._lock:
            if norm in self._path_cache:
                self._path_cache.move_to_end(norm)
                return self._path_cache[norm]

        # Traverse path hierarchy without holding _lock across listdir network I/O
        parts = [p for p in norm.split("/") if p]
        curr = "/"
        for part in parts:
            child_path = posixpath.join(curr, part)
            with self._lock:
                if child_path in self._path_cache:
                    self._path_cache.move_to_end(child_path)
                    curr = child_path
                    continue

            entries = self.listdir(curr)
            found = False
            for entry in entries:
                if entry.name == part or entry.path == child_path:
                    curr = child_path
                    found = True
                    break
            if not found:
                return None

        with self._lock:
            return self._path_cache.get(norm)

    def _trim_caches(self) -> None:
        """Evict least recently used cache entries beyond their limits (lock held)."""
        _trim_lru(self._path_cache, _PATH_CACHE_MAX, _ROOT_PATH_KEYS)
        _trim_lru(self._meta_cache, _META_CACHE_MAX)
        _trim_lru(self._dir_entries_cache, _DIR_ENTRIES_CACHE_MAX)

    def invalidate_cache(self, dir_path: Optional[str] = None) -> None:
        """Invalidate directory caches for dir_path or entire VFS if dir_path is empty/root."""
        with self._lock:
            if not dir_path or dir_path in ("/", ""):
                self._dir_entries_cache.clear()
                self._path_cache = _root_path_cache()
                self._meta_cache.clear()
            else:
                self._invalidate_dir(dir_path)

    def _invalidate_dir(self, dir_path: str) -> None:
        """Invalidate cache entries for a directory and its descendants."""
        with self._lock:
            norm = self._normalize_path(dir_path)
            self._dir_entries_cache.pop(norm, None)
            # Remove cached child paths
            if norm == "/":
                to_del = [p for p in self._path_cache if p not in ("/", "")]
            else:
                to_del = [p for p in self._path_cache if p.startswith(norm + "/")]
            for p in to_del:
                self._path_cache.pop(p, None)

    # --- Directory Listing & Stat --------------------------------------------

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._service:
                self.last_error = tr("Google Drive is not connected")
                return []
            service = self._service
            quota_stale = (time.time() - self._storage_quota_time > 120)

        norm = self._normalize_path(path)
        folder_id = self._resolve_id(norm)
        if not folder_id:
            with self._lock:
                self.last_error = safe_tr("Directory not found: %s", norm)
            return []

        try:
            if quota_stale:
                try:
                    q_resp = self._execute_request(
                        service.about().get(fields="storageQuota"), service
                    )
                    quota = q_resp.get("storageQuota", {})
                    with self._lock:
                        if self._connected and self._service is service:
                            self._update_storage_quota_from_dict(quota)
                except Exception:  # quota is informational; listing continues
                    logger.debug("Google Drive storage quota refresh failed", exc_info=True)

            entries: list[RemoteEntry] = []
            new_paths: dict[str, str] = {}
            new_metas: dict[str, dict] = {}
            name_counts: dict[str, int] = {}
            page_token = None

            while True:
                response = self._retry(
                    lambda pt=page_token: self._execute_request(
                        service.files().list(
                            q=f"'{folder_id}' in parents and trashed = false",
                            fields="nextPageToken, files(id, name, mimeType, size, modifiedTime, webViewLink)",
                            pageToken=pt,
                            pageSize=1000,
                        ),
                        service,
                    )
                )

                for item in response.get("files", []):
                    item_id = item.get("id", "")
                    raw_name = item.get("name", "Untitled")
                    mime = item.get("mimeType", "")
                    is_dir = (mime == "application/vnd.google-apps.folder")

                    # Drive allows "/" and ".." in names; never let them become path syntax.
                    display_name = sanitize_display_name(raw_name)
                    # Google Docs export extension handling
                    if mime in DOCS_EXPORT_MAP:
                        target_ext = DOCS_EXPORT_MAP[mime]["ext"]
                        if not display_name.lower().endswith(target_ext):
                            display_name = display_name + target_ext

                    # Disambiguate duplicate filenames in the same folder
                    if display_name in name_counts:
                        name_counts[display_name] += 1
                        idx = name_counts[display_name]
                        base, ext = posixpath.splitext(display_name)
                        display_name = f"{base} ({idx}){ext}"
                    else:
                        name_counts[display_name] = 0

                    child_path = posixpath.join(norm, display_name)
                    new_paths[child_path] = item_id
                    new_metas[item_id] = item

                    size = int(item.get("size", 0)) if not is_dir else -1
                    mtime = _parse_iso_time(item.get("modifiedTime", ""))

                    entries.append(
                        RemoteEntry(
                            name=display_name,
                            path=child_path,
                            is_dir=is_dir,
                            size=size,
                            mtime=mtime,
                        )
                    )

                page_token = response.get("nextPageToken")
                if not page_token:
                    break

            with self._lock:
                if self._connected and self._service is service:
                    self._path_cache.update(new_paths)
                    for key in new_paths:
                        self._path_cache.move_to_end(key)
                    self._meta_cache.update(new_metas)
                    for key in new_metas:
                        self._meta_cache.move_to_end(key)
                    self._dir_entries_cache[norm] = entries
                    self._dir_entries_cache.move_to_end(norm)
                    self._trim_caches()
            return entries

        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            logger.error("GDriveVFS.listdir(%r) failed: %s", path, ex)
            return []

    def stat(self, path: str) -> Optional[RemoteEntry]:
        with self._lock:
            if not self._connected or not self._service:
                return None

        norm = self._normalize_path(path)
        if norm == "/":
            return RemoteEntry(name="/", path="/", is_dir=True)

        parent = posixpath.dirname(norm)
        entries = self.listdir(parent)
        for e in entries:
            if e.path == norm or e.name == posixpath.basename(norm):
                return e
        return None

    # --- File Transfer --------------------------------------------------------

    def _find_child_id(
        self, parent_id: str, name: str, service: Any = None
    ) -> Optional[str]:
        """Return the fileId of the first non-trashed child with *name* in *parent_id*, or None."""
        if service is None:
            with self._lock:
                service = self._service
        if not service:
            return None
        # Errors propagate: a failed lookup must not read as "absent", or the
        # caller would create a duplicate file instead of overwriting.
        # Escape backslashes and single-quotes in the name per GDrive query syntax
        safe_name = name.replace("\\", "\\\\").replace("'", "\\'")
        q = (
            f"'{parent_id}' in parents"
            f" and name = '{safe_name}'"
            f" and trashed = false"
        )
        resp = self._execute_request(
            service.files().list(q=q, fields="files(id)", pageSize=1),
            service,
        )
        files = resp.get("files", [])
        return files[0]["id"] if files else None

    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._service:
                self.last_error = tr("Google Drive is not connected")
                return False
            service = self._service

        file_id = self._resolve_id(remote_path)
        if not file_id:
            with self._lock:
                self.last_error = safe_tr("File not found on Google Drive: %s", remote_path)
            return False

        with self._lock:
            cached_meta = self._meta_cache.get(file_id)
            if cached_meta is not None:
                self._meta_cache.move_to_end(file_id)
            meta = dict(cached_meta or {})
        mime = meta.get("mimeType", "")
        http = self._get_thread_http(service)

        try:
            os.makedirs(os.path.dirname(os.path.abspath(local_path)), exist_ok=True)
            with open(local_path, "wb") as f_out:
                if mime in DOCS_EXPORT_MAP:
                    export_mime = DOCS_EXPORT_MAP[mime]["mime"]
                    request = service.files().export_media(fileId=file_id, mimeType=export_mime)
                else:
                    request = service.files().get_media(fileId=file_id)

                if http is not None and hasattr(request, "http"):
                    request.http = http

                downloader = MediaIoBaseDownload(f_out, request)
                done = False
                while not done:
                    status, done = downloader.next_chunk()
                    if status and progress_callback:
                        progress_callback(int(status.resumable_progress), int(status.total_size or 0))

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
            if not self._connected or not self._service:
                self.last_error = tr("Google Drive is not connected")
                return False
            service = self._service

        norm = self._normalize_path(remote_path)
        if norm == "/":
            with self._lock:
                self.last_error = tr("Cannot upload to root as a file")
            return False

        parent_dir = posixpath.dirname(norm)
        target_name = posixpath.basename(norm)

        parent_id = self._resolve_id(parent_dir)
        if not parent_id:
            with self._lock:
                self.last_error = safe_tr("Target directory does not exist: %s", parent_dir)
            return False

        media = None
        http = self._get_thread_http(service)
        try:
            media = MediaFileUpload(local_path, resumable=True)

            # Check if a file with the same name already exists in the parent.
            # GDrive allows multiple files with the same name; we use update()
            # to overwrite rather than create(), which would produce a duplicate.
            existing_id = self._find_child_id(parent_id, target_name, service=service)

            if existing_id:
                # Update content of the existing file (name / parents unchanged).
                request = service.files().update(
                    fileId=existing_id,
                    media_body=media,
                    fields="id",
                )
            else:
                file_metadata = {
                    "name": target_name,
                    "parents": [parent_id],
                }
                request = service.files().create(
                    body=file_metadata, media_body=media, fields="id"
                )

            if http is not None and hasattr(request, "http"):
                request.http = http

            response = None
            while response is None:
                status, response = (
                    request.next_chunk(http=http) if http is not None else request.next_chunk()
                )
                if status and progress_callback:
                    progress_callback(int(status.resumable_progress), int(status.total_size or 0))

            with self._lock:
                if self._connected and self._service is service:
                    self._storage_quota_time = 0.0  # Force quota refresh next time
                    self._invalidate_dir(parent_dir)
                    if response and response.get("id"):
                        self._path_cache[norm] = response["id"]
                        self._trim_caches()
            return True
        except VFSTransferCancelledError:
            with self._lock:
                self.last_error = "Cancelled"
            return False
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            return False
        finally:
            if media is not None:
                fd = getattr(media, "_fd", None)
                if fd is not None and not getattr(fd, "closed", True):
                    with contextlib.suppress(OSError):
                        fd.close()

    # --- File & Folder Operations --------------------------------------------

    def mkdir(self, path: str) -> bool:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._service:
                self.last_error = tr("Google Drive is not connected")
                return False
            service = self._service

        norm = self._normalize_path(path)
        if norm == "/":
            return True

        parent_dir = posixpath.dirname(norm)
        folder_name = posixpath.basename(norm)

        parent_id = self._resolve_id(parent_dir)
        if not parent_id:
            with self._lock:
                self.last_error = safe_tr("Target directory does not exist: %s", parent_dir)
            return False

        try:
            meta = {
                "name": folder_name,
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [parent_id],
            }
            res = self._execute_request(
                service.files().create(body=meta, fields="id"), service
            )
            new_id = res.get("id")
            with self._lock:
                if self._connected and self._service is service:
                    self._invalidate_dir(parent_dir)
                    if new_id:
                        self._path_cache[norm] = new_id
                        self._trim_caches()
            return True
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            return False

    def remove(self, path: str) -> bool:
        """Soft-delete an item to Google Drive Trash."""
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._service:
                self.last_error = tr("Google Drive is not connected")
                return False
            service = self._service

        norm = self._normalize_path(path)
        if norm == "/":
            with self._lock:
                self.last_error = tr("Cannot remove root directory")
            return False

        file_id = self._resolve_id(norm)
        if not file_id:
            with self._lock:
                self.last_error = safe_tr("File not found on Google Drive: %s", norm)
            return False

        try:
            self._execute_request(
                service.files().update(fileId=file_id, body={"trashed": True}),
                service,
            )
            with self._lock:
                if self._connected and self._service is service:
                    self._storage_quota_time = 0.0  # Force quota refresh next time
                    self._meta_cache.pop(file_id, None)
                    self._invalidate_dir(posixpath.dirname(norm))
            return True
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            return False

    def rmdir(self, path: str) -> bool:
        """Remove an empty directory; the API delete is recursive, so check first."""
        norm = self._normalize_path(path)
        if norm == "/":
            with self._lock:
                self.last_error = tr("Cannot remove root directory")
            return False
        if not self._require_empty_dir(path):
            return False
        return self.remove(path)

    def rename(self, old_path: str, new_path: str) -> bool:
        with self._lock:
            self.last_error = ""
            if not self._connected or not self._service:
                self.last_error = tr("Google Drive is not connected")
                return False
            service = self._service

        old_norm = self._normalize_path(old_path)
        new_norm = self._normalize_path(new_path)
        if old_norm == "/" or new_norm == "/":
            with self._lock:
                self.last_error = tr("Cannot rename root directory")
            return False

        file_id = self._resolve_id(old_norm)
        if not file_id:
            with self._lock:
                self.last_error = safe_tr("File not found on Google Drive: %s", old_norm)
            return False

        if old_norm == new_norm:
            return True

        old_parent = posixpath.dirname(old_norm)
        new_parent = posixpath.dirname(new_norm)
        new_name = posixpath.basename(new_norm)

        try:
            body: dict[str, Any] = {"name": new_name}
            kwargs: dict[str, Any] = {"fileId": file_id, "body": body}

            if old_parent != new_parent:
                old_pid = self._resolve_id(old_parent)
                new_pid = self._resolve_id(new_parent)
                if not old_pid or not new_pid:
                    with self._lock:
                        self.last_error = safe_tr("Target directory does not exist: %s", new_parent)
                    return False
                kwargs["addParents"] = new_pid
                kwargs["removeParents"] = old_pid

            self._execute_request(service.files().update(**kwargs), service)
            with self._lock:
                if self._connected and self._service is service:
                    self._meta_cache.pop(file_id, None)
                    self._invalidate_dir(old_parent)
                    if old_parent != new_parent:
                        self._invalidate_dir(new_parent)
            return True
        except Exception as ex:
            with self._lock:
                self.last_error = str(ex)
            return False
