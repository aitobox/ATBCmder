# tests/test_vfs_delete_worker.py
import pytest
from unittest.mock import patch, MagicMock
from atbcmder.core.file_ops import VFSDeleteWorker

@patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance")
def test_vfs_delete_worker(mock_get_instance):
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt", "vfs://sftp://user@host/path/dir"])
    
    mock_vm = MagicMock()
    mock_get_instance.return_value = mock_vm
    mock_fs = MagicMock()
    
    # Return (fs, clean_path)
    def mock_get_fs(path):
        if "file" in path:
            return mock_fs, "/path/file.txt"
        else:
            return mock_fs, "/path/dir"
            
    mock_vm.get_fs.side_effect = mock_get_fs
    
    def mock_info(path):
        if "file" in path:
            return {"type": "file"}
        else:
            return {"type": "directory"}
            
    mock_fs.info.side_effect = mock_info
    
    worker.run()
    
    mock_fs.rm.assert_any_call("/path/file.txt", recursive=True)
    mock_fs.rm.assert_any_call("/path/dir", recursive=True)


@patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance")
def test_vfs_delete_worker_recursive(mock_get_instance):
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/parent_dir"])
    
    mock_vm = MagicMock()
    mock_get_instance.return_value = mock_vm
    mock_fs = MagicMock()
    
    mock_vm.get_fs.return_value = (mock_fs, "/path/parent_dir")
    
    mock_fs.info.return_value = {"type": "directory"}

    finished_signals = []
    worker.finished.connect(lambda ok, msg: finished_signals.append((ok, msg)))

    worker.run()

    mock_fs.rm.assert_called_once_with("/path/parent_dir", recursive=True)
    assert len(finished_signals) == 1
    assert finished_signals[0][0] is True


@patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance")
def test_vfs_delete_worker_cancel(mock_get_instance):
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt"])
    worker.cancel()

    finished_signals = []
    worker.finished.connect(lambda ok, msg: finished_signals.append((ok, msg)))

    worker.run()

    assert len(finished_signals) == 1
    assert finished_signals[0] == (False, "Cancelled")
