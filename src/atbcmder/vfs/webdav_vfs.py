"""
WebDAV VFS driver using webdavclient3.
"""

from __future__ import annotations

import email.utils
import functools
import logging
import os
import stat
import sys
from typing import Any, Callable, Optional

# Fix PySide6 shibokensupport bug in Python 3.12 when inspecting six.moves importers
try:
    import six
    if hasattr(six, "_SixMetaPathImporter") and not hasattr(six._SixMetaPathImporter, "_path"):
        six._SixMetaPathImporter._path = ""
except Exception:
    pass

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry
from atbcmder.core.i18n import tr

logger = logging.getLogger(__name__)


def _handle_webdav_errors(func: Callable) -> Callable:
    @functools.wraps(func)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return func(self, *args, **kwargs)
        except Exception as e:
            if isinstance(e, ImportError):
                raise e
            err_msg = str(e)
            logger.error("WebDAV error in %s: %s", func.__name__, err_msg)
            self.last_error = err_msg
            # Issue 8: if connect() raises, ensure _connected is reset to False.
            if func.__name__ == "connect":
                self.close()
            if func.__name__ == "listdir":
                return []
            if func.__name__ == "stat":
                return None
            return False
    return wrapper



def _parse_time(time_str: str | None) -> float:
    if not time_str:
        return 0.0
    try:
        parsed = email.utils.parsedate_to_datetime(time_str)
        return parsed.timestamp()
    except Exception:
        return 0.0


class WebDAVVFS(BaseNetworkVFS):
    """WebDAV VFS driver backed by webdavclient3."""

    def __init__(self, url: VFSURL, password: str = "", verify_ssl: bool = True) -> None:
        super().__init__(url, password)
        self._verify_ssl = verify_ssl
        self._client: Any = None
        self._remote_root = self._url.path.rstrip('/')

    def _normalize_target_path(self, path: str) -> str:
        if not path:
            return "/"
        target = path
        if self._remote_root and (target == self._remote_root or target.startswith(self._remote_root + '/')):
            target = target[len(self._remote_root):] or '/'
        if not target.startswith("/"):
            target = "/" + target
        return target

    @_handle_webdav_errors
    def connect(self) -> bool:
        try:
            from webdav3.client import Client  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "webdavclient3 is required for WebDAV. Install with: conda install -n ATBCmder webdavclient3"
            ) from exc

        is_https = self._url.scheme == "webdavs" or self._port == 443
        scheme = "https" if is_https else "http"
        port_part = f":{self._port}" if self._port else ""
        webdav_hostname = f"{scheme}://{self._url.host}{port_part}"

        options = {
            'webdav_hostname': webdav_hostname,
            'webdav_login': self._url.user if self._url.user else "",
            'webdav_password': self._password
        }
        if self._remote_root:
            options['webdav_root'] = self._remote_root

        self._client = Client(options)
        self._client.verify = self._verify_ssl
        if not self._verify_ssl:
            logger.warning("WebDAV: TLS certificate verification is disabled for %s", webdav_hostname)

        # Attempt check(); fallback to list() for WebDAV servers like Alist / OpenList that return 405 on OPTIONS /
        try:
            self._client.check()
        except Exception:
            self._client.list("")

        self._connected = True
        self.last_error = ""
        return True

    def close(self) -> None:
        if self._client and hasattr(self._client, 'session') and self._client.session:
            try:
                self._client.session.close()
            except Exception:
                pass
        self._client = None
        self._connected = False

    def _dict_to_entry(self, base_path: str, info: dict) -> RemoteEntry:
        name = info.get("name", "")
        if name and "/" in name.rstrip("/"):
            name = name.rstrip("/").split("/")[-1]

        isdir = info.get("isdir", False)
        if isinstance(isdir, str):
            isdir = isdir.lower() == "true"

        size = info.get("size", 0)
        try:
            size = int(size) if size else 0
        except ValueError:
            size = 0

        mtime = _parse_time(info.get("modified"))

        mode = stat.S_IFDIR | 0o755 if isdir else stat.S_IFREG | 0o644

        rel_path = info.get("path", "")
        if rel_path.startswith("/"):
            if self._remote_root and not rel_path.startswith(self._remote_root):
                full_entry_path = self._remote_root.rstrip("/") + rel_path
            else:
                full_entry_path = rel_path
        else:
            base = base_path.rstrip("/")
            full_entry_path = f"{base}/{name}" if name else base

        if isdir and not full_entry_path.endswith("/"):
            full_entry_path += "/"

        return RemoteEntry(
            name=name or os.path.basename(full_entry_path.rstrip("/")),
            path=full_entry_path,
            is_dir=isdir,
            size=size,
            mtime=mtime,
            mode=mode,
        )

    @_handle_webdav_errors
    def listdir(self, path: str = "") -> list[RemoteEntry]:
        self.last_error = ""
        if not self._client:
            return []

        target = self._normalize_target_path(path)
        items = self._client.list(target, get_info=True)
        if not items:
            return []

        entries = []
        target_norm = target.rstrip("/")

        for item in items:
            item_path = item.get("path", "")
            if item_path.rstrip("/") == target_norm or item_path.rstrip("/") == self._remote_root.rstrip("/"):
                continue

            entry = self._dict_to_entry(path or self._remote_root or "/", item)
            if entry.name and entry.name not in (".", ".."):
                entries.append(entry)

        return entries

    @_handle_webdav_errors
    def stat(self, path: str) -> Optional[RemoteEntry]:
        if not self._client:
            return None
        target = self._normalize_target_path(path)
        info = self._client.info(target)
        if not info:
            return None
        return self._dict_to_entry(path, info)

    @_handle_webdav_errors
    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        if not self._client:
            return False
        target = self._normalize_target_path(remote_path)
        self._client.download_sync(target, local_path)
        if progress_callback and os.path.exists(local_path):
            size = os.path.getsize(local_path)
            progress_callback(size, size)
        return True

    @_handle_webdav_errors
    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        if not self._client:
            return False
        target = self._normalize_target_path(remote_path)
        self._client.upload_sync(target, local_path)
        if progress_callback and os.path.exists(local_path):
            size = os.path.getsize(local_path)
            progress_callback(size, size)
        return True


    @_handle_webdav_errors
    def rmdir(self, path: str) -> bool:
        if not self._client:
            return False
        target = self._normalize_target_path(path)
        # Check if directory is empty to avoid accidental recursive deletion
        entries = self.listdir(path)
        if entries:
            self.last_error = tr("Directory not empty")
            return False
        self._client.clean(target)
        return True

    @_handle_webdav_errors
    def remove(self, path: str) -> bool:
        if not self._client:
            return False
        target = self._normalize_target_path(path)
        self._client.clean(target)
        return True

    @_handle_webdav_errors
    def mkdir(self, path: str) -> bool:
        if not self._client:
            return False
        target = self._normalize_target_path(path)
        self._client.mkdir(target)
        return True

    @_handle_webdav_errors
    def rename(self, old_path: str, new_path: str) -> bool:
        if not self._client:
            return False
        old_target = self._normalize_target_path(old_path)
        new_target = self._normalize_target_path(new_path)
        self._client.move(remote_path_from=old_target, remote_path_to=new_target)
        return True