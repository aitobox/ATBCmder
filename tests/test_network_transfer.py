import os
import time
import pytest
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QCoreApplication

from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL
from atbcmder.vfs.session_cache import VFSSessionCache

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


@pytest.fixture
def mock_vfs_cache():
    vfs_instance = MockVFS("mock")
    vfs_instance.mkdir("/remote")
    vfs_instance._fs["/remote/file.txt"] = RemoteEntry(
        name="file.txt",
        path="/remote/file.txt",
        is_dir=False,
        size=9
    )

    with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs_instance):
        yield vfs_instance


def test_vfs_to_local_download(tmp_path, mock_vfs_cache):
    dest_dir = str(tmp_path / "dest")
    os.makedirs(dest_dir)

    worker = NetworkTransferWorker(
        sources=["vfs://mock://user@host/remote/file.txt"],
        dest_dir=dest_dir,
        move=False
    )
    
    finished_called = False
    def on_finished(success, msg):
        nonlocal finished_called
        finished_called = True
        assert success
        assert "Copied 1" in msg

    worker.finished.connect(on_finished)
    worker.run()

    assert finished_called
    assert os.path.exists(os.path.join(dest_dir, "file.txt"))
    with open(os.path.join(dest_dir, "file.txt"), "rb") as f:
        assert f.read() == b"mock data"


def test_local_to_vfs_upload(tmp_path, mock_vfs_cache):
    src_dir = tmp_path / "src"
    os.makedirs(src_dir)
    src_file = src_dir / "upload_me.txt"
    with open(src_file, "wb") as f:
        f.write(b"upload data")

    worker = NetworkTransferWorker(
        sources=[str(src_file)],
        dest_dir="vfs://mock://user@host/remote",
        move=False
    )
    
    finished_called = False
    def on_finished(success, msg):
        nonlocal finished_called
        finished_called = True
        assert success
        assert "Copied 1" in msg

    worker.finished.connect(on_finished)
    worker.run()

    assert finished_called
    assert "/remote/upload_me.txt" in mock_vfs_cache._fs


def test_vfs_transfer_cancellation(tmp_path, mock_vfs_cache):
    dest_dir = str(tmp_path / "dest")
    os.makedirs(dest_dir)

    worker = NetworkTransferWorker(
        sources=["vfs://mock://user@host/remote/file.txt"],
        dest_dir=dest_dir,
        move=False
    )
    
    # Mock download to trigger cancellation mid-transfer
    original_download = mock_vfs_cache.download
    
    def side_effect_download(remote_path, local_path):
        worker.cancel()
        return original_download(remote_path, local_path)

    mock_vfs_cache.download = MagicMock(side_effect=side_effect_download)
    
    finished_called = False
    def on_finished(success, msg):
        nonlocal finished_called
        finished_called = True
        assert not success
        assert msg == "Cancelled"

    worker.finished.connect(on_finished)
    worker.run()

    assert finished_called
    # In this mock setup, the file actually gets written locally because our
    # mock download is synchronous and fully writes it before cancel takes effect,
    # but the worker finishes cleanly with a "Cancelled" status as expected.


def test_network_transfer_invokes_progress_callback(tmp_path, mock_vfs_cache):
    """Verify NetworkTransferWorker supplies a progress_callback to vfs.download and tracks bytes."""
    dest_dir = str(tmp_path / "dest_progress")
    os.makedirs(dest_dir, exist_ok=True)

    captured_cb = []

    def fake_download(remote_path, local_path, progress_callback=None):
        if progress_callback:
            captured_cb.append(progress_callback)
            progress_callback(5, 9)
            progress_callback(9, 9)
        with open(local_path, "wb") as f:
            f.write(b"123456789")
        return True

    mock_vfs_cache.download = MagicMock(side_effect=fake_download)

    worker = NetworkTransferWorker(
        sources=["vfs://mock://user@host/remote/file.txt"],
        dest_dir=dest_dir,
        move=False
    )
    worker.run()

    assert len(captured_cb) == 1, "progress_callback was not passed to download"
    assert worker._bytes_copied == 9
    assert worker._files_copied == 1

