"""
Samba/CIFS VFS driver using smbprotocol (optional dependency).
"""

from __future__ import annotations

from typing import Optional

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry


class SambaVFS(BaseNetworkVFS):
    """Samba/CIFS VFS driver backed by smbprotocol."""

    def __init__(self, url: VFSURL, password: str = "", share: str = "") -> None:
        super().__init__(url, password)
        self._share = share

    def connect(self) -> bool:
        try:
            import smbprotocol  # type: ignore[import-untyped]  # noqa: F401
        except ImportError as exc:
            raise ImportError(
                "smbprotocol is required for Samba. Install with: conda install -n ATBDoubleCMD smbprotocol"
            ) from exc
        # TODO: implement connection using smbprotocol.session.Session
        self._connected = True
        return True

    def close(self) -> None:
        self._connected = False

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        return []

    def stat(self, path: str) -> Optional[RemoteEntry]:
        return None

    def download(self, remote_path: str, local_path: str) -> bool:
        return False

    def upload(self, local_path: str, remote_path: str) -> bool:
        return False

    def rmdir(self, path: str) -> bool:
        return False

    def remove(self, path: str) -> bool:
        return False

    def mkdir(self, path: str) -> bool:
        return False

    def rename(self, old_path: str, new_path: str) -> bool:
        return False