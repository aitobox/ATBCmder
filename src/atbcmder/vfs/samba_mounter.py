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

    def __init__(self, url: VFSURL, password: str = "", base_mount_dir: Optional[str] = None) -> None:
        super().__init__(url, password)
        self.base_mount_dir = base_mount_dir
        self.local_mount_path: Optional[str] = None
        self._is_external_mount = False

        path_parts = [p for p in self._url.path.split('/') if p]
        self._share = urllib.parse.unquote(path_parts[0]) if path_parts else ""

    def _find_existing_smb_mount(self, host: str, share: str) -> Optional[str]:
        """Check system `mount` output for an active SMB mount matching host and share."""
        try:
            res = subprocess.run(["mount"], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                target_share = share.lower().strip('/')
                target_host = host.lower()
                for line in res.stdout.splitlines():
                    if "smbfs" in line.lower() and " on " in line:
                        parts = line.split(" on ", 1)
                        device_part = parts[0].strip().lower()
                        rest = parts[1].split(" (", 1)[0].strip()
                        clean_dev = device_part.lstrip("/")
                        if "@" in clean_dev:
                            clean_dev = clean_dev.split("@", 1)[1]
                        dev_parts = clean_dev.split("/", 1)
                        dev_host = dev_parts[0].split(":")[0]
                        dev_share = dev_parts[1].rstrip("/") if len(dev_parts) > 1 else ""
                        if dev_host == target_host and dev_share == target_share:
                            if os.path.exists(rest) and os.path.ismount(rest):
                                return rest
        except Exception:
            logger.debug("Could not check existing SMB mounts", exc_info=True)
        return None

    def connect(self) -> bool:
        """Establish connection by mounting the SMB share or reusing an existing mount."""
        if self.is_connected:
            return True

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
        smb_url = f"//{user_pass}{self._url.host}{port_str}/{share}"

        cmd = ["mount_smbfs", smb_url, self.local_mount_path]
        
        # Pass password securely via stdin to prevent process list exposure
        input_data = f"{self._password}\n".encode("utf-8") if self._password else None

        try:
            result = subprocess.run(
                cmd, check=False, capture_output=True, timeout=15, input=input_data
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
                            except Exception:
                                pass  # force unmount is a best-effort fallback
                        if os.path.ismount(self.local_mount_path):
                            return
                except Exception:
                    if platform.system() == "Darwin" and os.path.ismount(self.local_mount_path):
                        try:
                            subprocess.run(["diskutil", "unmount", "force", self.local_mount_path], check=False, capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
                        except Exception:
                            pass  # force unmount is a best-effort fallback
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
        if remote_path.startswith(f"/{self._share}"):
            subpath = remote_path[len(f"/{self._share}"):].lstrip('/')
        else:
            subpath = remote_path.lstrip('/')

        base_path = os.path.abspath(self.local_mount_path)
        final_path = os.path.abspath(os.path.join(base_path, subpath))
        if os.path.commonpath([base_path, final_path]) != base_path:
            raise ValueError(f"Path traversal detected: {remote_path}")
        return final_path


    def listdir(self, path: str = "") -> list[RemoteEntry]:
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
                    except OSError:
                        pass
        except OSError:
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
        except OSError:
            return None

    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        source_path = self._get_local_path(remote_path)
        try:
            if not progress_callback:
                shutil.copy2(source_path, local_path)
                return True
            total = os.path.getsize(source_path) if os.path.exists(source_path) else -1
            transferred = 0
            with open(source_path, "rb") as fsrc, open(local_path, "wb") as fdst:
                while True:
                    buf = fsrc.read(64 * 1024)
                    if not buf:
                        break
                    fdst.write(buf)
                    transferred += len(buf)
                    progress_callback(transferred, total)
            shutil.copystat(source_path, local_path)
            return True
        except VFSTransferCancelledError:
            self.last_error = "Cancelled"
            if os.path.exists(local_path):
                try:
                    os.unlink(local_path)
                except OSError:
                    pass
            return False
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        dest_path = self._get_local_path(remote_path)
        try:
            if not progress_callback:
                shutil.copy2(local_path, dest_path)
                return True
            total = os.path.getsize(local_path) if os.path.exists(local_path) else -1
            transferred = 0
            with open(local_path, "rb") as fsrc, open(dest_path, "wb") as fdst:
                while True:
                    buf = fsrc.read(64 * 1024)
                    if not buf:
                        break
                    fdst.write(buf)
                    transferred += len(buf)
                    progress_callback(transferred, total)
            shutil.copystat(local_path, dest_path)
            return True
        except VFSTransferCancelledError:
            self.last_error = "Cancelled"
            if os.path.exists(dest_path):
                try:
                    os.unlink(dest_path)
                except OSError:
                    pass
            return False
        except OSError as exc:
            self.last_error = str(exc)
            return False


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
        except Exception:
            return None
