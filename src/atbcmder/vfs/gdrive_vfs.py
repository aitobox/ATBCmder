"""
Google Drive VFS driver using google-api-python-client (optional dependency).
"""

from __future__ import annotations

from typing import Optional

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry


class GDriveVFS(BaseNetworkVFS):
    """Google Drive VFS driver backed by google-api-python-client."""

    def __init__(self, url: VFSURL, password: str = "", token_path: str = "") -> None:
        super().__init__(url, password)
        self._token_path = token_path

    def connect(self) -> bool:
        try:
            from google.oauth2.credentials import Credentials  # type: ignore[import-untyped]  # noqa: F401
        except ImportError as exc:
            raise ImportError(
                "google-api-python-client is required for Google Drive. "
                "Install with: pip install google-api-python-client google-auth-oauthlib"
            ) from exc
        # TODO: implement OAuth2 flow + drive API client
        self._connected = True
        return True

    def close(self) -> None:
        self._connected = False

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        return []

    def stat(self, path: str) -> Optional[RemoteEntry]:
        return None

    def download(self, remote_path: str, local_path: str, progress_callback: Optional[Any] = None) -> bool:
        return False

    def upload(self, local_path: str, remote_path: str, progress_callback: Optional[Any] = None) -> bool:
        return False


    def rmdir(self, path: str) -> bool:
        return False

    def remove(self, path: str) -> bool:
        return False

    def mkdir(self, path: str) -> bool:
        return False

    def rename(self, old_path: str, new_path: str) -> bool:
        return False