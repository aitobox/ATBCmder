"""
SFTP VFS driver using paramiko.
"""

from __future__ import annotations

import logging
import stat
import posixpath
from typing import Optional, Callable, Any, TypeVar, cast

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry
from atbcmder.core.i18n import tr

logger = logging.getLogger(__name__)

F = TypeVar('F', bound=Callable[..., Any])

def _handle_sftp_errors(func: F) -> F:
    def wrapper(self, *args, **kwargs):
        import paramiko
        if not self._sftp:
            return False
        try:
            return func(self, *args, **kwargs)
        except (IOError, OSError, paramiko.SSHException) as e:
            logger.error("SFTP error in %s: %s", func.__name__, e)
            self.last_error = str(e)
            return False
    return cast(F, wrapper)


class SFTPVFS(BaseNetworkVFS):
    """SFTP VFS driver backed by paramiko."""

    def __init__(self, url: VFSURL, password: str = "") -> None:
        super().__init__(url, password)
        self._ssh = None   # type: Any
        self._sftp = None  # type: Any

    def connect(self) -> bool:
        try:
            import paramiko
        except ImportError as exc:
            raise ImportError(
                tr("paramiko is required for SFTP. Install with: conda install -n ATBCmder paramiko")
            ) from exc

        try:
            self._ssh = paramiko.SSHClient()
            try:
                self._ssh.load_system_host_keys()
            except Exception:
                pass
            # C1-3 fix: WarningPolicy logs unknown host keys rather than silently
            # trusting them (AutoAddPolicy). Combined with load_system_host_keys()
            # above, known hosts are properly verified; only genuinely new hosts
            # emit a warning instead of silently accepting an attacker's key.
            self._ssh.set_missing_host_key_policy(paramiko.WarningPolicy())
            
            user = self._url.user or ""
            pw = self._password or ""
            port = self._port or 22
            
            self._ssh.connect(
                hostname=self._url.host,
                port=port,
                username=user,
                password=pw,
                timeout=self.CONNECT_TIMEOUT
            )
            self._sftp = self._ssh.open_sftp()
            self._connected = True
            return True
        except Exception as e:
            logger.error("SFTP connect error: %s", e)
            self.close()
            self._connected = False
            return False

    def close(self) -> None:
        if self._sftp:
            try:
                self._sftp.close()
            except Exception as e:
                logger.debug("SFTP close error: %s", e)
            self._sftp = None
        if self._ssh:
            try:
                self._ssh.close()
            except Exception as e:
                logger.debug("SFTP close error: %s", e)
            self._ssh = None
        self._connected = False

    def _attr_to_entry(self, attr: Any, base_path: str) -> RemoteEntry:
        # map st_mode to is_dir, size, mtime
        is_dir = stat.S_ISDIR(attr.st_mode) if attr.st_mode is not None else False
        is_link = stat.S_ISLNK(attr.st_mode) if attr.st_mode is not None else False
        size = attr.st_size if attr.st_size is not None else -1
        mtime = float(attr.st_mtime) if attr.st_mtime is not None else 0.0
        mode = attr.st_mode if attr.st_mode is not None else 0
        
        name = attr.filename or ""
        full = f"{base_path.rstrip('/')}/{name}" if name else base_path
        
        return RemoteEntry(
            name=name,
            path=full,
            is_dir=is_dir,
            is_link=is_link,
            size=size if not is_dir else -1,
            mtime=mtime,
            mode=mode,
        )

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        import paramiko
        if not self._sftp:
            return []
        remote = path or self._url.path
        if not remote:
            remote = "/"
            
        entries: list[RemoteEntry] = []
        try:
            for attr in self._sftp.listdir_attr(remote):
                if attr.filename in (".", ".."):
                    continue
                entries.append(self._attr_to_entry(attr, remote))
            return entries
        except (IOError, OSError, paramiko.SSHException) as e:
            logger.error("SFTP listdir error for %s: %s", remote, e)
            self.last_error = str(e)
            return []

    def stat(self, path: str) -> Optional[RemoteEntry]:
        import paramiko
        if not self._sftp:
            return None
        path = posixpath.normpath(path)
        try:
            attr = self._sftp.stat(path)
            # paramiko stat does not set filename, so we set it manually
            attr.filename = posixpath.basename(path) or "/"
            return self._attr_to_entry(attr, posixpath.dirname(path))
        except (IOError, OSError, paramiko.SSHException) as e:
            logger.error("SFTP stat error for %s: %s", path, e)
            self.last_error = str(e)
            return None

    @_handle_sftp_errors
    def download(self, remote_path: str, local_path: str) -> bool:
        self._sftp.get(remote_path, local_path)
        return True

    @_handle_sftp_errors
    def upload(self, local_path: str, remote_path: str) -> bool:
        self._sftp.put(local_path, remote_path)
        return True

    @_handle_sftp_errors
    def rmdir(self, path: str) -> bool:
        self._sftp.rmdir(path)
        return True

    @_handle_sftp_errors
    def remove(self, path: str) -> bool:
        self._sftp.remove(path)
        return True

    @_handle_sftp_errors
    def mkdir(self, path: str) -> bool:
        self._sftp.mkdir(path)
        return True

    @_handle_sftp_errors
    def rename(self, old_path: str, new_path: str) -> bool:
        self._sftp.rename(old_path, new_path)
        return True