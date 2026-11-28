"""
FTP/FTPS VFS driver using ftplib (stdlib).
"""

from __future__ import annotations

import datetime
import ftplib
import functools
import logging
import os
from typing import Optional, Callable, Any, TypeVar, cast

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry
from atbcmder.vfs.exceptions import VFSTransferCancelledError

logger = logging.getLogger(__name__)

F = TypeVar('F', bound=Callable[..., Any])

def _handle_ftp_errors(func: F) -> F:
    @functools.wraps(func)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        self.last_error = ""
        if not self._ensure_connected():
            if func.__name__ == "listdir":
                return []
            if func.__name__ == "stat":
                return None
            return False
        try:
            return func(self, *args, **kwargs)
        except Exception as e:
            err_msg = str(e)
            logger.error("FTP error in %s: %s", func.__name__, err_msg)
            self.last_error = err_msg
            self.close()
            if func.__name__ == "listdir":
                return []
            if func.__name__ == "stat":
                return None
            return False
    return cast(F, wrapper)


class FTPVFS(BaseNetworkVFS):
    """FTP/FTPS VFS driver backed by ftplib."""

    def __init__(
        self,
        url: VFSURL,
        password: str = "",
        tls: bool = False,
        passive: bool = True,
        encoding: str = "utf-8",
        timeout: int = 0,
        verify_ssl: bool = True,
    ) -> None:
        super().__init__(url, password)
        if timeout > 0:
            self.CONNECT_TIMEOUT = timeout
        self._tls = tls or (url.scheme == "ftps")
        self._passive = passive
        self._verify_ssl = verify_ssl
        self._ftp: ftplib.FTP | ftplib.FTP_TLS | None = None
        self._encoding: str = encoding or "utf-8"

    def _set_encoding(self, encoding: str) -> None:
        self._encoding = encoding
        if self._ftp:
            self._ftp.encoding = encoding
            if hasattr(self._ftp, "sock") and self._ftp.sock:
                try:
                    self._ftp.file = self._ftp.sock.makefile("r", encoding=encoding)
                except Exception as exc:
                    logger.debug("FTP control socket makefile skipped: %s", exc)  # control socket may not be open yet; next connect re-creates it

    def _ensure_connected(self) -> bool:
        if self._ftp is not None and self._connected:
            try:
                if hasattr(self._ftp, "sock") and self._ftp.sock:
                    self._ftp.sock.settimeout(10.0)
                self._ftp.voidcmd("NOOP")
                if hasattr(self._ftp, "sock") and self._ftp.sock:
                    self._ftp.sock.settimeout(float(self.CONNECT_TIMEOUT))
                return True
            except Exception:
                logger.debug("FTP connection lost (NOOP failed), attempting reconnect...")
                self.close()

        return self.connect()

    def connect(self) -> bool:
        try:
            if self._tls:
                from atbcmder.vfs.ftps_fsspec import ftps_ssl_context
                self._ftp = ftplib.FTP_TLS(context=ftps_ssl_context(self._verify_ssl))
            else:
                self._ftp = ftplib.FTP()
            self._ftp.connect(self._url.host, self._port, timeout=self.CONNECT_TIMEOUT)
            user = self._url.user or "anonymous"
            pw = self._password or ""
            self._ftp.login(user, pw)
            if self._tls and hasattr(self._ftp, "prot_p"):
                self._ftp.prot_p()  # type: ignore[attr-defined]
            self._ftp.set_pasv(self._passive)
            self._set_encoding(self._encoding or "utf-8")
            self._connected = True
            self._has_mlsd = True
            self.last_error = ""
            return True
        except Exception as exc:
            logger.error("FTP connect error: %s", exc)
            self.last_error = str(exc)
            self.close()
            self._connected = False
            return False

    def close(self) -> None:
        if self._ftp:
            try:
                self._ftp.quit()
            except Exception:
                try:
                    self._ftp.close()
                except Exception as exc:
                    logger.debug("FTP close failed cleanly: %s", exc)  # connection may already be closed
        self._ftp = None
        self._connected = False

    def _mlsd_fetch(self, remote: str) -> Optional[list[tuple[str, dict]]]:
        if not self._ftp or not getattr(self, "_has_mlsd", True):
            return None
        current_enc = getattr(self._ftp, "encoding", "utf-8")
        encs = [current_enc, self._encoding, "utf-8", "gbk", "gb18030", "latin-1"]
        seen = set()
        enc_list = [e for e in encs if e and not (e in seen or seen.add(e))]

        for enc in enc_list:
            try:
                self._set_encoding(enc)
                return list(self._ftp.mlsd(remote))
            except UnicodeError as ue:
                logger.debug("FTP MLSD decoding failed with encoding %s (%s), reconnecting...", enc, ue)
                self.close()
                if not self._ensure_connected():
                    return None
            except ftplib.error_perm as ep:
                logger.debug("FTP MLSD not supported: %s", ep)
                self._has_mlsd = False
                return None
            except Exception as exc:
                logger.debug("FTP MLSD failed for %s with encoding %s: %s", remote, enc, exc)
                self.close()
                self._ensure_connected()
                return None
        return None

    @_handle_ftp_errors
    def listdir(self, path: str = "") -> list[RemoteEntry]:
        if not self._ftp:
            return []
        remote = path or self._url.path
        if not remote:
            remote = "/"

        entries: list[RemoteEntry] = []

        # 1. Try MLSD (RFC 3659) with encoding auto-detection
        items = self._mlsd_fetch(remote)
        if items is not None:
            for name, facts in items:
                if name in (".", ".."):
                    continue
                ftype = str(facts.get("type") or "").lower()
                is_dir = ftype in ("dir", "cdir", "pdir")
                is_link = "slink" in ftype or "symlink" in ftype
                try:
                    size = int(facts.get("size", -1)) if not is_dir else -1
                except (ValueError, TypeError):
                    size = -1

                mtime = 0.0
                mod_str = facts.get("modify")
                if mod_str and len(mod_str) >= 14:
                    try:
                        dt = datetime.datetime.strptime(mod_str[:14], "%Y%m%d%H%M%S")
                        dt = dt.replace(tzinfo=datetime.timezone.utc)
                        mtime = dt.timestamp()
                    except ValueError:
                        pass

                full = f"{remote.rstrip('/')}/{name}"
                entries.append(RemoteEntry(
                    name=name,
                    path=full,
                    is_dir=is_dir,
                    is_link=is_link,
                    size=size,
                    mtime=mtime
                ))
            return entries

        # 2. Fallback to LIST with encoding auto-detection
        lines: list[str] = []

        current_enc = getattr(self._ftp, "encoding", "utf-8") if self._ftp else "utf-8"
        encs = [current_enc, self._encoding, "utf-8", "gbk", "gb18030", "latin-1"]
        seen = set()
        enc_list = [e for e in encs if e and not (e in seen or seen.add(e))]

        for enc in enc_list:
            if not self._ftp:
                break
            try:
                self._set_encoding(enc)
                lines.clear()
                self._ftp.retrlines(f"LIST {remote}", lines.append)
                break
            except UnicodeError:
                self.close()
                if not self._ensure_connected():
                    break
            except ftplib.error_perm as e:
                logger.error("FTP LIST error for %s with encoding %s: %s", remote, enc, e)
                self.last_error = str(e)
                break
            except Exception as e:
                logger.error("FTP LIST error for %s with encoding %s: %s", remote, enc, e)
                self.last_error = str(e)
                self.close()
                break

        for line in lines:
            entry = self._parse_list_line(line, remote)
            if entry and entry.name not in (".", ".."):
                entries.append(entry)
        return entries

    def _parse_list_line(self, line: str, base_path: str) -> Optional[RemoteEntry]:
        """Parse a single LIST output line (Unix-style or DOS-style)."""
        line = line.rstrip("\r\n")
        parts = line.split(None, 8)
        if len(parts) >= 9 and parts[0] and parts[0][0] in ("d", "-", "l"):
            perms = parts[0]
            name = parts[8]
            is_dir = perms.startswith("d")
            is_link = perms.startswith("l")
            if is_link and " -> " in name:
                name = name.split(" -> ", 1)[0]
            size_str = parts[4]
            try:
                size = int(size_str)
            except ValueError:
                size = -1
        elif len(line.split(None, 3)) == 4:
            # Fallback to DOS style
            parts = line.split(None, 3)
            is_dir = parts[2] == "<DIR>"
            is_link = False
            name = parts[3]
            try:
                size = -1 if is_dir else int(parts[2])
            except ValueError:
                size = -1
        else:
            return None
        if not name:
            return None
        full = f"{base_path.rstrip('/')}/{name}"
        return RemoteEntry(
            name=name,
            path=full,
            is_dir=is_dir,
            is_link=is_link,
            size=size if not is_dir else -1,
            mode=0,
        )

    @_handle_ftp_errors
    def stat(self, path: str) -> Optional[RemoteEntry]:
        if not self._ftp:
            return None
        norm = path.rstrip("/")
        if not norm:
            return RemoteEntry(name="/", path="/", is_dir=True, size=-1, mtime=0.0)
        name = norm.rsplit("/", 1)[-1] if "/" in norm else norm

        # Try MLST first
        try:
            res = self._ftp.sendcmd(f"MLST {norm}")
            for line in res.split('\n'):
                if line.startswith(' '):
                    line = line.strip()
                    if ';' in line:
                        facts_str = line.split(' ', 1)[0]
                        facts = {}
                        for part in facts_str.split(';'):
                            if '=' in part:
                                k, v = part.split('=', 1)
                                facts[k.lower()] = v

                        ftype = str(facts.get("type") or "").lower()
                        is_dir = ftype in ("dir", "cdir", "pdir")
                        is_link = "slink" in ftype or "symlink" in ftype
                        try:
                            size = int(facts.get("size", -1)) if not is_dir else -1
                        except (ValueError, TypeError):
                            size = -1
                        mtime = 0.0
                        mod_str = facts.get("modify")
                        if mod_str and len(mod_str) >= 14:
                            try:
                                dt = datetime.datetime.strptime(mod_str[:14], "%Y%m%d%H%M%S")
                                dt = dt.replace(tzinfo=datetime.timezone.utc)
                                mtime = dt.timestamp()
                            except ValueError:
                                pass

                        return RemoteEntry(
                            name=name,
                            path=norm,
                            is_dir=is_dir,
                            is_link=is_link,
                            size=size,
                            mtime=mtime
                        )
        except ftplib.all_errors:
            pass

        parent = norm.rsplit("/", 1)[0] if "/" in norm else ""
        if not parent:
            parent = "/"
        entries = self.listdir(parent)
        for e in entries:
            if e.name == name:
                return e
        return None

    def _run_transfer_with_encoding_retry(
        self,
        remote_path: str,
        attempt_fn: Callable[[], None],
        *,
        on_cancel: Optional[Callable[[], None]] = None,
    ) -> bool:
        """Execute a file transfer command, retrying encodings only when needed.

        Avoids tearing down and reconnecting 4x on protocol 5xx errors where the
        encoded command bytes do not change (e.g. ASCII paths).
        """
        orig_encoding = self._encoding or "utf-8"
        encs = [orig_encoding, "gbk", "utf-8", "gb18030", "latin-1"]
        seen: set[str] = set()
        enc_list = [e for e in encs if e and not (e in seen or seen.add(e))]

        perm_failed_bytes: set[bytes] = set()
        last_exc: Exception | None = None
        for enc in enc_list:
            try:
                encoded_path = remote_path.encode(enc)
            except (UnicodeEncodeError, LookupError) as ue:
                last_exc = ue
                continue
            if encoded_path in perm_failed_bytes:
                continue

            try:
                self._set_encoding(enc)
                attempt_fn()
                return True
            except VFSTransferCancelledError:
                self.last_error = "Cancelled"
                self.close()
                if on_cancel:
                    on_cancel()
                return False
            except UnicodeError as exc:
                last_exc = exc
                logger.debug("FTP transfer retry after UnicodeError (%s) for %s: %s", enc, remote_path, exc)
                if not isinstance(exc, UnicodeEncodeError):
                    self.close()
                    if not self._ensure_connected():
                        break
            except ftplib.error_perm as exc:
                last_exc = exc
                perm_failed_bytes.add(encoded_path)
                if remote_path.isascii() or str(exc).startswith("530"):
                    break
                logger.debug("FTP transfer retry with encoding %s after 5xx for %s: %s", enc, remote_path, exc)
            except Exception as exc:
                last_exc = exc
                break

        if self._ftp is not None and self._encoding != orig_encoding:
            self._set_encoding(orig_encoding)
        if last_exc:
            self.last_error = str(last_exc)
        return False

    @_handle_ftp_errors
    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        if not self._ftp:
            return False

        def _cleanup_local() -> None:
            if os.path.exists(local_path):
                try:
                    os.unlink(local_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass

        def _attempt() -> None:
            if not self._ftp:
                raise ftplib.error_temp("Not connected")
            transferred = 0
            with open(local_path, "wb") as f:
                def _write_chunk(data: bytes) -> None:
                    nonlocal transferred
                    f.write(data)
                    transferred += len(data)
                    if progress_callback:
                        progress_callback(transferred, -1)

                self._ftp.retrbinary(f"RETR {remote_path}", _write_chunk)

        ok = self._run_transfer_with_encoding_retry(
            remote_path, _attempt, on_cancel=_cleanup_local
        )
        if not ok:
            _cleanup_local()
        return ok

    @_handle_ftp_errors
    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        if not self._ftp:
            return False
        total_size = os.path.getsize(local_path) if os.path.exists(local_path) else -1

        class _ProgressReader:
            def __init__(self, stream: Any, total: int, cb: Optional[Callable[[int, int], None]]) -> None:
                self._stream = stream
                self._total = total
                self._cb = cb
                self._cur = 0

            def read(self, blocksize: int = 8192) -> bytes:
                chunk = self._stream.read(blocksize)
                if chunk and self._cb:
                    self._cur += len(chunk)
                    self._cb(self._cur, self._total)
                return chunk

        def _attempt() -> None:
            if not self._ftp:
                raise ftplib.error_temp("Not connected")
            with open(local_path, "rb") as f:
                reader = _ProgressReader(f, total_size, progress_callback)
                self._ftp.storbinary(f"STOR {remote_path}", reader)

        return self._run_transfer_with_encoding_retry(remote_path, _attempt)


    @_handle_ftp_errors
    def rmdir(self, path: str) -> bool:
        if not self._ftp:
            return False
        self._ftp.rmd(path)
        return True

    @_handle_ftp_errors
    def remove(self, path: str) -> bool:
        if not self._ftp:
            return False
        self._ftp.delete(path)
        return True

    @_handle_ftp_errors
    def mkdir(self, path: str) -> bool:
        if not self._ftp:
            return False
        self._ftp.mkd(path)
        return True

    @_handle_ftp_errors
    def rename(self, old_path: str, new_path: str) -> bool:
        if not self._ftp:
            return False
        self._ftp.rename(old_path, new_path)
        return True