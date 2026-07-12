"""
WebDAV VFS driver using webdavclient3.
"""

from __future__ import annotations

import functools
import logging
import os
import stat
from typing import Any, Callable, Optional
import email.utils

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry

logger = logging.getLogger(__name__)


def _handle_webdav_errors(func: Callable) -> Callable:
    @functools.wraps(func)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return func(self, *args, **kwargs)
        except Exception as e:
            if isinstance(e, ImportError):
                raise e
            logger.error("WebDAV error in %s: %s", func.__name__, e)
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

    @_handle_webdav_errors
    def connect(self) -> bool:
        try:
            from webdav3.client import Client  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "webdavclient3 is required for WebDAV. Install with: conda install -n ATBDoubleCMD webdavclient3"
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

        self._client = Client(options)
        self._client.verify = self._verify_ssl

        self._client.check()
        self._connected = True
        return True

    def close(self) -> None:
        self._client = None
        self._connected = False

    def _dict_to_entry(self, path: str, info: dict) -> RemoteEntry:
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

        entry_path = info.get("path", path)
        if not entry_path.startswith("/"):
            if path.endswith("/"):
                entry_path = path + name
            else:
                entry_path = path + "/" + name

        return RemoteEntry(
            name=name or os.path.basename(entry_path.rstrip("/")),
            path=entry_path,
            is_dir=isdir,
            size=size,
            mtime=mtime,
            mode=mode,
        )

    @_handle_webdav_errors
    def listdir(self, path: str = "") -> list[RemoteEntry]:
        if not self._client:
            return []

        target = path or "/"
        if not target.startswith("/"):
            target = "/" + target

        items = self._client.list(target, get_info=True)
        if not items:
            return []

        entries = []
        target_norm = target.rstrip("/")

        for item in items:
            item_path = item.get("path", "")
            if item_path.rstrip("/") == target_norm:
                continue

            entry = self._dict_to_entry(target, item)
            if entry.name and entry.name not in (".", ".."):
                entries.append(entry)

        return entries

    @_handle_webdav_errors
    def stat(self, path: str) -> Optional[RemoteEntry]:
        if not self._client:
            return None
        info = self._client.info(path)
        if not info:
            return None
        return self._dict_to_entry(path, info)

    @_handle_webdav_errors
    def download(self, remote_path: str, local_path: str) -> bool:
        if not self._client:
            return False
        self._client.download_sync(remote_path, local_path)
        return True

    @_handle_webdav_errors
    def upload(self, local_path: str, remote_path: str) -> bool:
        if not self._client:
            return False
        self._client.upload_sync(remote_path, local_path)
        return True

    @_handle_webdav_errors
    def rmdir(self, path: str) -> bool:
        if not self._client:
            return False
        self._client.clean(path)
        return True

    @_handle_webdav_errors
    def remove(self, path: str) -> bool:
        if not self._client:
            return False
        self._client.clean(path)
        return True

    @_handle_webdav_errors
    def mkdir(self, path: str) -> bool:
        if not self._client:
            return False
        self._client.mkdir(path)
        return True

    @_handle_webdav_errors
    def rename(self, old_path: str, new_path: str) -> bool:
        if not self._client:
            return False
        self._client.move(remote_path_from=old_path, remote_path_to=new_path)
        return True