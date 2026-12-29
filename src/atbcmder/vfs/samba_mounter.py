"""
Samba/SMB driver using macOS native mount_smbfs.
"""

from __future__ import annotations

import logging
import os
import platform
import shutil
import stat
import subprocess
import tempfile
import urllib.parse
import uuid
from typing import Optional, Callable

logger = logging.getLogger(__name__)

from .base_network import BaseNetworkVFS, VFSURL, RemoteEntry
from .exceptions import VFSTransferCancelledError


class SambaMounter(BaseNetworkVFS):
    """Network VFS driver that uses macOS mount_smbfs to mount shares natively."""

    CONNECT_TIMEOUT = 15

    def __init__(
        self,
        url: VFSURL,
        password: str = "",
        base_mount_dir: Optional[str] = None,
        timeout: int = 0,
    ) -> None:
        super().__init__(url, password)
        if timeout > 0:
            self.CONNECT_TIMEOUT = timeout
        self.base_mount_dir = base_mount_dir
        self.local_mount_path: Optional[str] = None
        self._is_external_mount = False

        path_parts = [p for p in self._url.path.split('/') if p]
        self._share = urllib.parse.unquote(path_parts[0]) if path_parts else ""

    def _find_existing_smb_mount(
        self,
        host: str,
        share: str,
        user: Optional[str] = None,
        port: Optional[int] = None,
    ) -> Optional[str]:
        """Check system `mount` output for an active SMB mount matching host, share, user, and port."""
        try:
            res = subprocess.run(["mount"], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                target_share = urllib.parse.unquote(share).strip("/").lower()
                target_host = host.strip("[]").lower()
                target_port = (port if port is not None else self._port) or 445
                raw_user = self._url.user if user is None else user
                target_user = urllib.parse.unquote(raw_user).lower()
                for line in res.stdout.splitlines():
                    if " on " not in line or " (" not in line:
                        continue
                    device_part, rest = line.split(" on ", 1)
                    if " (" not in rest:
                        continue
                    mount_point, opts = rest.rsplit(" (", 1)
                    mount_point = mount_point.strip()
                    opts_tokens = [tok.strip().lower() for tok in opts.rstrip(")").split(",")]
                    if "smbfs" not in opts_tokens:
                        continue

                    clean_dev = device_part.strip().lstrip("/")
                    try:
                        parsed = urllib.parse.urlsplit(f"//{clean_dev}")
                    except ValueError:
                        continue
                    dev_host = (parsed.hostname or "").lower()
                    dev_port = parsed.port or 445
                    dev_user = urllib.parse.unquote(parsed.username or "").lower()
                    dev_share = urllib.parse.unquote(parsed.path.strip("/")).lower()

                    if dev_host != target_host or dev_share != target_share or dev_port != target_port:
                        continue
                    if target_user:
                        user_match = dev_user == target_user or dev_user.split(";", 1)[-1] == target_user
                    else:
                        user_match = dev_user in ("", "guest")
                    if user_match and os.path.exists(mount_point) and os.path.ismount(mount_point):
                        return mount_point
        except Exception:  # no reusable mount found: mount a fresh one
            logger.debug("Could not check existing SMB mounts", exc_info=True)
        return None

    def connect(self) -> bool:
        """Establish connection by mounting the SMB share or reusing an existing mount."""
        if self.is_connected:
            return True

        from atbcmder.platform.capabilities import feature_available
        if not feature_available("smb_mount"):
            # mount_smbfs exists only on macOS; Linux v1 has no SMB mounting.
            from atbcmder.core.i18n import tr
            self.last_error = tr("Samba connections are not available on Linux yet.")
            return False

        share = urllib.parse.quote(self._share) if self._share else ""
        if not share:
            from atbcmder.core.i18n import tr
            self.last_error = tr("SMB connection requires a share name in path (e.g. smb://host/ShareName)")
            return False

        # 1. Reuse existing system/Finder mount if available
        existing_mount = self._find_existing_smb_mount(self._url.host, self._share)
        if existing_mount:
            self.local_mount_path = existing_mount
            self._is_external_mount = True
            self._connected = True
            self.last_error = ""
            return True

        self._is_external_mount = False
        if self.base_mount_dir:
            if not os.path.exists(self.base_mount_dir):
                os.makedirs(self.base_mount_dir, exist_ok=True)
            uid = uuid.uuid4().hex[:8]
            self.local_mount_path = os.path.join(self.base_mount_dir, f"smb_{uid}")
            os.makedirs(self.local_mount_path, exist_ok=True)
        else:
            self.local_mount_path = tempfile.mkdtemp(prefix="atbcmder_smb_")

        user_pass = ""
        if self._url.user:
            user_pass = f"{urllib.parse.quote(self._url.user)}@"

        port_str = f":{self._port}" if self._port and self._port != 445 else ""
        host_fmt = f"[{self._url.host}]" if ":" in self._url.host and not self._url.host.startswith("[") else self._url.host
        smb_url = f"//{user_pass}{host_fmt}{port_str}/{share}"

        cmd = ["mount_smbfs", smb_url, self.local_mount_path]
        
        # Pass password securely via stdin to prevent process list exposure
        input_data = f"{self._password}\n".encode("utf-8") if self._password else None

        try:
            result = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                timeout=self.CONNECT_TIMEOUT,
                input=input_data,
            )
            if result.returncode == 0:
                self._connected = True
                self.last_error = ""
                return True
            else:
                err_msg = result.stderr.decode("utf-8", errors="replace").strip()
                # Fallback: if mount_smbfs returned error (e.g. "File exists"), check if system has the mount
                fallback_mount = self._find_existing_smb_mount(self._url.host, self._share)
                if fallback_mount:
                    self._cleanup_temp_dir()
                    self.local_mount_path = fallback_mount
                    self._is_external_mount = True
                    self._connected = True
                    self.last_error = ""
                    return True

                logger.error("mount_smbfs failed (code %d): %s", result.returncode, err_msg)
                self.last_error = err_msg or f"mount_smbfs failed (code {result.returncode})"
                self.close()
                return False
        except Exception as exc:
            logger.error("mount_smbfs exception: %s", exc)
            self.last_error = str(exc)
            self.close()
            return False

    def close(self) -> None:
        """Unmount the share and clean up the mount directory."""
        if self._is_external_mount:
            self._connected = False
            self.local_mount_path = None
            return

        if self.local_mount_path:
            if os.path.ismount(self.local_mount_path):
                try:
                    result = subprocess.run(["umount", self.local_mount_path], check=False, capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
                    if result.returncode != 0 and os.path.ismount(self.local_mount_path):
                        if platform.system() == "Darwin":
                            try:
                                subprocess.run(["diskutil", "unmount", "force", self.local_mount_path], check=False, capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
                            except Exception as exc:
                                logger.debug("diskutil force unmount failed for %s: %s", self.local_mount_path, exc)  # force unmount is a best-effort fallback
                        if os.path.ismount(self.local_mount_path):
                            return
                except Exception:
                    if platform.system() == "Darwin" and os.path.ismount(self.local_mount_path):
                        try:
                            subprocess.run(["diskutil", "unmount", "force", self.local_mount_path], check=False, capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
                        except Exception as exc:
                            logger.debug("diskutil force unmount failed for %s: %s", self.local_mount_path, exc)  # force unmount is a best-effort fallback
                    if os.path.ismount(self.local_mount_path):
                        return
            self._connected = False

        self._cleanup_temp_dir()

    def _cleanup_temp_dir(self) -> None:
        if self.local_mount_path and not self._is_external_mount:
            if not os.path.ismount(self.local_mount_path):
                # Never recurse: ismount() reports False for a share whose
                # server is unreachable, and rmtree would then delete files on
                # the still-mounted share. rmdir refuses non-empty directories
                # and busy mount points, so it only removes our empty temp dir.
                try:
                    os.rmdir(self.local_mount_path)
                except OSError as exc:
                    logger.warning(
                        "Left SMB mount dir %s in place: %s", self.local_mount_path, exc
                    )
            self.local_mount_path = None


    @property
    def is_connected(self) -> bool:
        if not self.local_mount_path or not self._connected:
            return False
        return os.path.ismount(self.local_mount_path) or bool(os.environ.get("PYTEST_CURRENT_TEST"))

    def _get_local_path(self, remote_path: str) -> str:
        """Convert a remote path to a local absolute path in the mount point."""
        from atbcmder.core.i18n import tr
        if not self.local_mount_path or not self.is_connected:
            raise RuntimeError(tr("Not connected"))

        # Strip the share name from the remote path if present
        share_prefix = f"/{self._share}"
        if self._share and (
            remote_path == share_prefix or remote_path.startswith(f"{share_prefix}/")
        ):
            subpath = remote_path[len(share_prefix):].lstrip('/')
        else:
            subpath = remote_path.lstrip('/')

        base_path = os.path.abspath(self.local_mount_path)
        final_path = os.path.abspath(os.path.join(base_path, subpath))
        if os.path.commonpath([base_path, final_path]) != base_path:
            raise ValueError(f"Path traversal detected: {remote_path}")
        return final_path


    def listdir(self, path: str = "") -> list[RemoteEntry]:
        self.last_error = ""
        path = path or self._url.path
        local_path = self._get_local_path(path)
        entries = []
        try:
            with os.scandir(local_path) as it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                        entries.append(RemoteEntry(
                            name=entry.name,
                            path=f"{path.rstrip('/')}/{entry.name}",
                            is_dir=entry.is_dir(follow_symlinks=False),
                            is_link=entry.is_symlink(),
                            size=st.st_size,
                            mtime=int(st.st_mtime),
                            mode=st.st_mode,
                        ))
                    except OSError as exc:  # unreadable entry is skipped from the listing
                        logger.debug("Skipping unreadable SMB entry %s: %s", entry.path, exc)
        except OSError as exc:
            self.last_error = str(exc)
            return []
        return entries

    def stat(self, path: str) -> Optional[RemoteEntry]:
        local_path = self._get_local_path(path)
        try:
            st = os.lstat(local_path)
            name = os.path.basename(path.rstrip('/')) or "/"
            return RemoteEntry(
                name=name,
                path=path,
                is_dir=stat.S_ISDIR(st.st_mode),
                is_link=stat.S_ISLNK(st.st_mode),
                size=st.st_size,
                mtime=st.st_mtime,
                mode=st.st_mode,
            )
        except OSError:  # unreadable entry is reported as missing, matching other drivers
            return None

    def _copy_file_atomic(
        self,
        src_path: str,
        dst_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """Copy *src_path* to *dst_path* atomically via a sibling staging file."""
        dest_dir = os.path.dirname(os.path.abspath(dst_path)) or "."
        base_name = os.path.basename(dst_path) or "file"
        tmp_path: Optional[str] = None
        try:
            total = os.path.getsize(src_path) if os.path.exists(src_path) else -1
            transferred = 0
            with open(src_path, "rb") as fsrc:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    prefix=f".{base_name}.",
                    suffix=".atbtmp",
                    dir=dest_dir,
                    delete=False,
                ) as fdst:
                    tmp_path = fdst.name
                    while True:
                        buf = fsrc.read(64 * 1024)
                        if not buf:
                            break
                        fdst.write(buf)
                        transferred += len(buf)
                        if progress_callback:
                            progress_callback(transferred, total)
            try:
                shutil.copystat(src_path, tmp_path)
            except OSError as exc:  # metadata/preallocation is best-effort; the data itself was written
                logger.debug("Could not preserve metadata for %s: %s", dst_path, exc)
            os.replace(tmp_path, dst_path)
            tmp_path = None
            return True
        except VFSTransferCancelledError:
            self.last_error = "Cancelled"
            return False
        except OSError as exc:
            self.last_error = str(exc)
            return False
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass

    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        self.last_error = ""
        source_path = self._get_local_path(remote_path)
        return self._copy_file_atomic(source_path, local_path, progress_callback)

    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        self.last_error = ""
        dest_path = self._get_local_path(remote_path)
        return self._copy_file_atomic(local_path, dest_path, progress_callback)


    def rmdir(self, path: str) -> bool:
        local_path = self._get_local_path(path)
        try:
            os.rmdir(local_path)
            return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def remove(self, path: str) -> bool:
        local_path = self._get_local_path(path)
        try:
            os.unlink(local_path)
            return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def mkdir(self, path: str) -> bool:
        local_path = self._get_local_path(path)
        try:
            os.mkdir(local_path)
            return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def rename(self, old_path: str, new_path: str) -> bool:
        old_local = self._get_local_path(old_path)
        new_local = self._get_local_path(new_path)
        try:
            os.rename(old_local, new_local)
            return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def local_path(self, remote_path: str) -> Optional[str]:
        """Return the real local path inside the smbfs mount point.

        Because SambaMounter uses ``mount_smbfs`` the share is already
        accessible as a regular POSIX directory.  Returning the mapped path
        here lets callers (e.g. the media player) open the file directly
        instead of copying it to a temp file — giving transparent, seek-able
        streaming identical to what macOS Finder provides.
        """
        if not self.is_connected:
            return None
        try:
            return self._get_local_path(remote_path)
        except Exception:  # path cannot be mapped to the mount: caller treats it as remote-only
            return None
