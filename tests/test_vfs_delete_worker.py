# tests/test_vfs_delete_worker.py
import pytest
from unittest.mock import patch, MagicMock
from atbcmder.core.file_ops import VFSDeleteWorker
from atbcmder.vfs.base_network import RemoteEntry

@patch("atbcmder.core.file_ops.VFSSessionCache")
def test_vfs_delete_worker(mock_cache):
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt", "vfs://sftp://user@host/path/dir"])
    
    mock_driver = MagicMock()
    mock_cache.get_or_connect.return_value = mock_driver
    
    # Mock stat to distinguish file/dir
    def mock_stat(path):
        if "file" in path:
            return RemoteEntry(name="file.txt", path=path, size=0, is_dir=False, mtime=0)
        else:
            return RemoteEntry(name="dir", path=path, size=0, is_dir=True, mtime=0)
            
    mock_driver.stat.side_effect = mock_stat
    mock_driver.listdir_attr.return_value = [] # Empty dir for simplicity
    
    worker.run()
    
    mock_driver.remove.assert_called_once_with("/path/file.txt")
    mock_driver.rmdir.assert_called_once_with("/path/dir")


@patch("atbcmder.core.file_ops.VFSSessionCache")
def test_vfs_delete_worker_recursive(mock_cache):
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/parent_dir"])
    
    mock_driver = MagicMock()
    mock_cache.get_or_connect.return_value = mock_driver
    
    def mock_stat(path):
        if path == "/path/parent_dir":
            return RemoteEntry(name="parent_dir", path=path, size=0, is_dir=True, mtime=0)
        elif path == "/path/parent_dir/child.txt":
            return RemoteEntry(name="child.txt", path=path, size=0, is_dir=False, mtime=0)
        return None

    def mock_listdir_attr(path):
        if path == "/path/parent_dir":
            return [
                RemoteEntry(name=".", path="/path/parent_dir/.", size=0, is_dir=True, mtime=0),
                RemoteEntry(name="..", path="/path/parent_dir/..", size=0, is_dir=True, mtime=0),
                RemoteEntry(name="child.txt", path="/path/parent_dir/child.txt", size=0, is_dir=False, mtime=0),
            ]
        return []

    mock_driver.stat.side_effect = mock_stat
    mock_driver.listdir_attr.side_effect = mock_listdir_attr

    finished_signals = []
    worker.finished.connect(lambda ok, msg: finished_signals.append((ok, msg)))

    worker.run()

    mock_driver.remove.assert_called_once_with("/path/parent_dir/child.txt")
    mock_driver.rmdir.assert_called_once_with("/path/parent_dir")
    assert len(finished_signals) == 1
    assert finished_signals[0][0] is True


@patch("atbcmder.core.file_ops.VFSSessionCache")
def test_vfs_delete_worker_cancel(mock_cache):
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt"])
    worker.cancel()

    finished_signals = []
    worker.finished.connect(lambda ok, msg: finished_signals.append((ok, msg)))

    worker.run()

    assert len(finished_signals) == 1
    assert finished_signals[0] == (False, "Cancelled")
