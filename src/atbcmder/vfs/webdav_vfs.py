"""
WebDAV VFS driver using webdavclient3.
"""

from __future__ import annotations

import email.utils
import functools
import logging
import os
import re
import stat
from typing import IO, Any, Callable, Optional

logger = logging.getLogger(__name__)

# Fix PySide6 shibokensupport bug in Python 3.12 when inspecting six.moves importers
try:
    import six
    if hasattr(six, "_SixMetaPathImporter") and not hasattr(six._SixMetaPathImporter, "_path"):
        six._SixMetaPathImporter._path = ""
except Exception as exc:  # optional compatibility shim for old six versions
    logger.debug("six compatibility shim skipped: %s", exc)

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry
from atbcmder.vfs.exceptions import VFSTransferCancelledError


def _handle_webdav_errors(func: Callable) -> Callable:
    @functools.wraps(func)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        self.last_error = ""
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
    except (ValueError, TypeError):  # missing or malformed Last-Modified header
        return 0.0


class WebDAVVFS(BaseNetworkVFS):
    """WebDAV VFS driver backed by webdavclient3."""

    def __init__(
        self,
        url: VFSURL,
        password: str = "",
        verify_ssl: bool = True,
        timeout: int = 0,
    ) -> None:
        super().__init__(url, password)
        if timeout > 0:
            self.CONNECT_TIMEOUT = timeout
        self._verify_ssl = verify_ssl
        self._client: Any = None
        self._remote_root = self._url.path.rstrip('/')

    def _normalize_target_path(self, path: str) -> str:
        if not path:
            return "/"
        target = re.sub(r"/+", "/", path)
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
            'webdav_password': self._password,
            'webdav_timeout': self.CONNECT_TIMEOUT,
        }
        if self._remote_root:
            options['webdav_root'] = self._remote_root

        self._client = Client(options)
        self._client.verify = self._verify_ssl
        if hasattr(self._client, "session") and self._client.session is not None:
            self._client.session.verify = self._verify_ssl
        if not self._verify_ssl:
            logger.warning("WebDAV: TLS certificate verification is disabled for %s", webdav_hostname)

        # Attempt check(); fallback to list() for WebDAV servers like Alist / OpenList that return 405 on OPTIONS /
        try:
            if not self._client.check():
                self._client.list("")
        except Exception:
            self._client.list("")

        # Disable per-operation HEAD pre-checks once connected: servers such as
        # AList / OpenList and upstream cloud drives return 403 on HEAD for files
        # even though PROPFIND/GET/PUT/DELETE/MOVE succeed.
        if hasattr(self._client, "webdav") and hasattr(self._client.webdav, "disable_check"):
            self._client.webdav.disable_check = True

        self._connected = True
        self.last_error = ""
        return True

    def _request_auth(self) -> Optional[tuple[str, str]]:
        """Return HTTP basic auth credentials for direct session requests."""
        if self._url.user or self._password:
            return (str(self._url.user or ""), str(self._password or ""))
        return None

    def _build_request_url(self, target: str) -> str:
        """Build a percent-encoded request URL for *target*.

        ``webdavclient3.Client.get_url`` formats ``{hostname}{root}{path}``
        verbatim, so *path* must start with ``/`` and be percent-encoded.
        """
        quoted: Optional[str] = None
        try:
            from webdav3.urn import Urn  # type: ignore[import-untyped]

            candidate = Urn(target).quote()
            if isinstance(candidate, str) and candidate.startswith("/"):
                quoted = candidate
        except Exception:
            quoted = None
        if quoted is None:
            from urllib.parse import quote

            norm = target if target.startswith("/") else "/" + target
            quoted = quote(norm, safe="/")
        return self._client.get_url(quoted)

    def close(self) -> None:
        if self._client and hasattr(self._client, 'session') and self._client.session:
            try:
                self._client.session.close()
            except Exception as exc:
                logger.debug("WebDAV session close failed: %s", exc)  # session may already be closed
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
            if self._remote_root and not (
                rel_path == self._remote_root or rel_path.startswith(self._remote_root + "/")
            ):
                full_entry_path = self._remote_root.rstrip("/") + rel_path
            else:
                full_entry_path = rel_path
        else:
            base = base_path.rstrip("/")
            full_entry_path = f"{base}/{name}" if name else base

        if isdir and not full_entry_path.endswith("/"):
            full_entry_path += "/"

        return RemoteEntry(
            name=name or os.path.basename(full_entry_path.rstrip("/")) or ("/" if full_entry_path == "/" else ""),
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
            if item_path:
                item_norm = self._normalize_target_path(item_path).rstrip("/")
                if item_norm == target_norm or (
                    self._remote_root and item_path.rstrip("/") == self._remote_root.rstrip("/")
                ):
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
        webdav_cfg = getattr(self._client, "webdav", None)
        hostname = getattr(webdav_cfg, "hostname", None)
        if (
            isinstance(hostname, str)
            and hostname
            and hasattr(self._client, "execute_request")
            and hasattr(self._client, "get_full_path")
        ):
            # Single PROPFIND Depth: 0 avoids webdavclient3's HEAD pre-check
            # (which fails with 403 on AList/cloud backends) and also extracts
            # <D:collection/> so directories are accurately flagged as is_dir=True.
            from webdav3.client import WebDavXmlUtils  # type: ignore[import-untyped]
            from webdav3.urn import Urn  # type: ignore[import-untyped]

            urn = Urn(target)
            response = self._client.execute_request(
                action="info",
                path=urn.quote(),
                headers_ext=["Depth: 0"],
            )
            full_path = self._client.get_full_path(urn)
            resp_el = WebDavXmlUtils.extract_response_for_path(
                content=response.content,
                path=full_path,
                hostname=hostname,
            )
            info = WebDavXmlUtils.get_info_from_response(resp_el)
            info["isdir"] = len(resp_el.findall(".//{DAV:}collection")) > 0
            info["path"] = full_path
        else:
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
        try:
            if (
                progress_callback
                and hasattr(self._client, "session")
                and getattr(self._client, "session", None) is not None
                and hasattr(self._client, "get_url")
            ):
                url = self._build_request_url(target)
                resp = self._client.session.request(
                    "GET",
                    url,
                    auth=self._request_auth(),
                    stream=True,
                    timeout=self.CONNECT_TIMEOUT,
                    verify=self._verify_ssl,
                )
                try:
                    if hasattr(resp, "status_code") and isinstance(resp.status_code, int) and resp.status_code >= 400:
                        self.last_error = f"HTTP {resp.status_code}"
                        return False
                    headers = getattr(resp, "headers", {}) or {}
                    try:
                        total_size = int(headers.get("Content-Length", -1))
                    except (ValueError, TypeError):
                        total_size = -1
                    transferred = 0
                    os.makedirs(os.path.dirname(os.path.abspath(local_path)), exist_ok=True)
                    with open(local_path, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=65536):
                            if not chunk:
                                continue
                            f.write(chunk)
                            transferred += len(chunk)
                            progress_callback(transferred, total_size)
                    return True
                finally:
                    if hasattr(resp, "close"):
                        try:
                            resp.close()
                        except Exception as exc:
                            logger.debug("WebDAV response close failed: %s", exc)  # response may already be closed

            self._client.download_sync(target, local_path)
            if progress_callback and os.path.exists(local_path):
                size = os.path.getsize(local_path)
                progress_callback(size, size)
            return True
        except VFSTransferCancelledError:
            self.last_error = "Cancelled"
            if os.path.exists(local_path):
                try:
                    os.unlink(local_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            return False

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
        try:
            if (
                progress_callback
                and hasattr(self._client, "session")
                and getattr(self._client, "session", None) is not None
                and hasattr(self._client, "get_url")
                and os.path.exists(local_path)
            ):
                total_size = os.path.getsize(local_path)
                url = self._build_request_url(target)

                class _ProgressBody:
                    """Sized file-like body: requests then sends Content-Length
                    instead of chunked encoding (rejected by many WebDAV servers)."""

                    def __init__(self, stream: IO[bytes]) -> None:
                        self._f = stream
                        self._sent = 0

                    def __len__(self) -> int:
                        return total_size

                    def read(self, size: int = 65536) -> bytes:
                        chunk = self._f.read(size if size and size > 0 else 65536)
                        if chunk:
                            self._sent += len(chunk)
                            progress_callback(self._sent, total_size)
                        return chunk

                    def __iter__(self):
                        while True:
                            chunk = self.read(65536)
                            if not chunk:
                                break
                            yield chunk

                with open(local_path, "rb") as upload_fh:
                    body = _ProgressBody(upload_fh)
                    resp = self._client.session.request(
                        "PUT",
                        url,
                        auth=self._request_auth(),
                        data=body,
                        timeout=self.CONNECT_TIMEOUT,
                        verify=self._verify_ssl,
                    )
                try:
                    if hasattr(resp, "status_code") and isinstance(resp.status_code, int) and resp.status_code >= 400:
                        self.last_error = f"HTTP {resp.status_code}"
                        return False
                    return True
                finally:
                    if hasattr(resp, "close"):
                        try:
                            resp.close()
                        except Exception as exc:
                            logger.debug("WebDAV response close failed: %s", exc)  # response may already be closed

            self._client.upload_sync(target, local_path)
            if progress_callback and os.path.exists(local_path):
                size = os.path.getsize(local_path)
                progress_callback(size, size)
            return True
        except VFSTransferCancelledError:
            self.last_error = "Cancelled"
            # Remove the partially uploaded remote file.
            try:
                self.remove(remote_path)
            except Exception:  # best-effort cleanup; the operation's own result is already reported
                logger.debug("Could not remove partial remote file %s", remote_path, exc_info=True)
            return False


    @_handle_webdav_errors
    def rmdir(self, path: str) -> bool:
        if not self._client:
            return False
        target = self._normalize_target_path(path)
        # DELETE on a collection is recursive: refuse unless the listing
        # succeeded and is empty (a failed listing returns [] too).
        if not self._require_empty_dir(path):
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

    def makedirs(self, path: str) -> bool:
        """Recursively create directories below ``self._remote_root``."""
        target = self._normalize_target_path(path)
        parts = [p for p in target.split("/") if p]
        curr = self._remote_root
        for part in parts:
            curr = f"{curr}/{part}" if curr else f"/{part}"
            try:
                st = self.stat(curr)
            except Exception:
                st = None
            if st:
                if not st.is_dir:
                    return False
            else:
                if not self.mkdir(curr):
                    return False
        return True

    @_handle_webdav_errors
    def rename(self, old_path: str, new_path: str) -> bool:
        if not self._client:
            return False
        old_target = self._normalize_target_path(old_path)
        new_target = self._normalize_target_path(new_path)
        self._client.move(remote_path_from=old_target, remote_path_to=new_target)
        return True