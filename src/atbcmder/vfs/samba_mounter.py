"""
Samba/SMB driver using macOS native mount_smbfs.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import urllib.parse
import uuid
from typing import Optional

from .base_network import BaseNetworkVFS, VFSURL, RemoteEntry


class SambaMounter(BaseNetworkVFS):
    """Network VFS driver that uses macOS mount_smbfs to mount shares natively."""

    def __init__(self, url: VFSURL, password: str = "", base_mount_dir: Optional[str] = None) -> None:
        super().__init__(url, password)
        self.base_mount_dir = base_mount_dir
        self.local_mount_path: Optional[str] = None
        
        path_parts = [p for p in self._url.path.split('/') if p]
        self._share = urllib.parse.unquote(path_parts[0]) if path_parts else ""

    def connect(self) -> bool:
        """Establish connection by mounting the SMB share."""
        if self.is_connected:
            return True

        if self.base_mount_dir:
            if not os.path.exists(self.base_mount_dir):
                os.makedirs(self.base_mount_dir, exist_ok=True)
            uid = uuid.uuid4().hex[:8]
            self.local_mount_path = os.path.join(self.base_mount_dir, f"smb_{uid}")
            os.makedirs(self.local_mount_path, exist_ok=True)
        else:
            # Use a secure temp directory for the mount point
            self.local_mount_path = tempfile.mkdtemp(prefix="atbcmder_smb_")

        # Construct mount_smbfs command
        # Syntax: //user:pass@host/share
        # Note: self._url.path contains the share name and optionally a subpath
        # Example url path: /share/path. We need to extract the share name for the mount.
        # However, for simplicity and typical mount_smbfs usage, we can mount the root of the share.
        
        path_parts = [p for p in self._url.path.split('/') if p]
        share = urllib.parse.quote(self._share) if self._share else ""
        if not share:
            # If no share is specified, we cannot mount it via mount_smbfs easily without listing shares
            # But according to typical smb:// URI, it should contain a share.
            return False

        auth = ""
        if self._url.user:
            auth = f"{urllib.parse.quote(self._url.user)}@"

        port_str = f":{self._port}" if self._port and self._port != 445 else ""
        smb_url = f"//{auth}{self._url.host}{port_str}/{share}"

        cmd = ["mount_smbfs", smb_url, self.local_mount_path]
        stdin_data = f"{self._password}\n".encode("utf-8") if self._password else None

        try:
            result = subprocess.run(
                cmd, input=stdin_data, check=False, capture_output=True, timeout=15
            )
            if result.returncode == 0:
                self._connected = True
                return True
            else:
                self.close()
                return False
        except Exception:
            self.close()
            return False

    def close(self) -> None:
        """Unmount the share and clean up the mount directory."""
        if self.local_mount_path:
            if os.path.ismount(self.local_mount_path):
                try:
                    result = subprocess.run(["umount", self.local_mount_path], check=False, capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
                    if result.returncode != 0 and os.path.ismount(self.local_mount_path):
                        if platform.system() == "Darwin":
                            try:
                                subprocess.run(["diskutil", "unmount", "force", self.local_mount_path], check=False, capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
                            except Exception:
                                pass
                        if os.path.ismount(self.local_mount_path):
                            return
                except Exception:
                    if platform.system() == "Darwin" and os.path.ismount(self.local_mount_path):
                        try:
                            subprocess.run(["diskutil", "unmount", "force", self.local_mount_path], check=False, capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
                        except Exception:
                            pass
                    if os.path.ismount(self.local_mount_path):
                        return
            self._connected = False

        if self.local_mount_path:
            # Make sure it's not a mount point before attempting to delete
            if not os.path.ismount(self.local_mount_path):
                try:
                    os.rmdir(self.local_mount_path)
                except Exception:
                    pass
            self.local_mount_path = None

    @property
    def is_connected(self) -> bool:
        if not self.local_mount_path:
            return False
        # Check if it's an actual mount point. In testing, it might be mocked, or we rely on the internal flag
        # os.path.ismount returns True if path is a mount point
        return self._connected and os.path.ismount(self.local_mount_path)

    def _get_local_path(self, remote_path: str) -> str:
        """Convert a remote path to a local absolute path in the mount point."""
        if not self.local_mount_path:
            raise RuntimeError("Not connected")
        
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

    def download(self, remote_path: str, local_path: str) -> bool:
        source_path = self._get_local_path(remote_path)
        try:
            shutil.copy2(source_path, local_path)
            return True
        except OSError:
            return False

    def upload(self, local_path: str, remote_path: str) -> bool:
        dest_path = self._get_local_path(remote_path)
        try:
            shutil.copy2(local_path, dest_path)
            return True
        except OSError:
            return False

    def rmdir(self, path: str) -> bool:
        local_path = self._get_local_path(path)
        try:
            os.rmdir(local_path)
            return True
        except OSError:
            return False

    def remove(self, path: str) -> bool:
        local_path = self._get_local_path(path)
        try:
            os.unlink(local_path)
            return True
        except OSError:
            return False

    def mkdir(self, path: str) -> bool:
        local_path = self._get_local_path(path)
        try:
            os.mkdir(local_path)
            return True
        except OSError:
            return False

    def rename(self, old_path: str, new_path: str) -> bool:
        old_local = self._get_local_path(old_path)
        new_local = self._get_local_path(new_path)
        try:
            os.rename(old_local, new_local)
            return True
        except OSError:
            return False
