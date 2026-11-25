"""Shared in-memory network VFS fakes for transfer tests."""

from __future__ import annotations

import os

from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL


class MockVFS(BaseNetworkVFS):
    def __init__(self, scheme="test"):
        super().__init__(VFSURL(scheme=scheme, user="", password="", host="localhost", port=0, path="/"))
        self._fs = {}  # dict path -> RemoteEntry
        self._connected = True

    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        entries = []
        path_prefix = path.rstrip('/') + '/'
        for k, v in self._fs.items():
            if k.startswith(path_prefix) and k != path:
                rel = k[len(path_prefix):]
                if '/' not in rel:
                    entries.append(v)
        return entries

    def stat(self, path: str) -> RemoteEntry | None:
        return self._fs.get(path)

    def download(self, remote_path: str, local_path: str) -> bool:
        if remote_path not in self._fs:
            return False
        if not self._fs[remote_path].is_dir:
            with open(local_path, 'wb') as f:
                f.write(b"mock data")
            return True
        return False

    def upload(self, local_path: str, remote_path: str) -> bool:
        if not os.path.exists(local_path):
            return False
        if os.path.isdir(local_path):
            return False
        self._fs[remote_path] = RemoteEntry(
            name=os.path.basename(remote_path),
            path=remote_path,
            is_dir=False,
            size=os.path.getsize(local_path)
        )
        return True

    def rmdir(self, path: str) -> bool:
        if path in self._fs and self._fs[path].is_dir:
            del self._fs[path]
            return True
        return False

    def remove(self, path: str) -> bool:
        if path in self._fs and not self._fs[path].is_dir:
            del self._fs[path]
            return True
        return False

    def mkdir(self, path: str) -> bool:
        self._fs[path] = RemoteEntry(
            name=os.path.basename(path),
            path=path,
            is_dir=True
        )
        return True

    def rename(self, old_path: str, new_path: str) -> bool:
        if old_path in self._fs:
            entry = self._fs.pop(old_path)
            entry.path = new_path
            entry.name = os.path.basename(new_path)
            self._fs[new_path] = entry
            return True
        return False


class ContentVFS(MockVFS):
    """MockVFS that stores file bytes and can be told to fail uploads."""

    def __init__(self) -> None:
        super().__init__("mock")
        self.data: dict[str, bytes] = {}
        self.fail_uploads = False
        self.rename_refuses_existing = True  # like SFTP

    def put(self, path: str, content: bytes) -> None:
        self._fs[path] = RemoteEntry(name=os.path.basename(path), path=path, is_dir=False, size=len(content))
        self.data[path] = content

    def upload(self, local_path: str, remote_path: str) -> bool:
        if self.fail_uploads:
            # A failed transfer leaves a truncated object behind.
            self.put(remote_path, b"")
            return False
        with open(local_path, "rb") as fh:
            self.put(remote_path, fh.read())
        return True

    def download(self, remote_path: str, local_path: str) -> bool:
        if remote_path not in self.data:
            return False
        with open(local_path, "wb") as fh:
            fh.write(self.data[remote_path])
        return True

    def remove(self, path: str) -> bool:
        self.data.pop(path, None)
        return super().remove(path)

    def rename(self, old_path: str, new_path: str) -> bool:
        if self.rename_refuses_existing and new_path in self._fs:
            return False
        if old_path in self.data:
            self.data[new_path] = self.data.pop(old_path)
        return super().rename(old_path, new_path)
