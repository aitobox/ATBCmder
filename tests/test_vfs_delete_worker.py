# tests/test_vfs_delete_worker.py
import pytest
from unittest.mock import patch, MagicMock
from atbcmder.core.file_ops import VFSDeleteWorker
from atbcmder.vfs.vfs_manager import VFSManager
from fsspec.implementations.memory import MemoryFileSystem

@pytest.fixture
def setup_vfs():
    vm = VFSManager.get_instance()
    fs = MemoryFileSystem()
    fs.store.clear(); fs.pseudo_dirs.clear()
    
    # Setup test structure
    fs.mkdir("/path")
    fs.pipe_file("/path/file.txt", b"data")
    fs.mkdir("/path/dir")
    fs.mkdir("/path/parent_dir")
    fs.pipe_file("/path/parent_dir/child.txt", b"child")
    
    # Mock get_fs to return our MemoryFileSystem
    with patch.object(vm, 'get_fs', return_value=(fs, "")):
        yield fs

def test_vfs_delete_worker_success(setup_vfs, qtbot):
    fs = setup_vfs
    
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt", "vfs://sftp://user@host/path/dir"])
    
    # VFSManager returns the MemoryFileSystem, but we need to override the clean_path returned by get_fs
    # We patch it directly for these specific paths.
    def mock_get_fs(path):
        if "file.txt" in path:
            return (fs, "/path/file.txt")
        elif "dir" in path:
            return (fs, "/path/dir")
        return (fs, path)
        
    with patch.object(VFSManager.get_instance(), 'get_fs', side_effect=mock_get_fs):
        worker.run()
        
    assert not fs.exists("/path/file.txt")
    assert not fs.exists("/path/dir")

def test_vfs_delete_worker_cancellation(setup_vfs, qtbot):
    fs = setup_vfs
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt"])
    worker.cancel()
    
    def mock_get_fs(path):
        return (fs, "/path/file.txt")
        
    with patch.object(VFSManager.get_instance(), 'get_fs', side_effect=mock_get_fs):
        finished_signals = []
        worker.finished.connect(lambda ok, msg: finished_signals.append((ok, msg)))
        worker.run()
        
    assert len(finished_signals) == 1
    assert finished_signals[0] == (False, "Cancelled")
    # File should still exist because it was cancelled
    assert fs.exists("/path/file.txt")

def test_vfs_delete_worker_retry_on_error(setup_vfs, qtbot):
    fs = setup_vfs
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt"])
    
    call_count = 0
    original_rm = fs.rm
    
    def mock_rm(path, *args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise Exception("Simulated connection drop")
        return original_rm(path, *args, **kwargs)
        
    def mock_get_fs(path):
        return (fs, "/path/file.txt")
        
    with patch.object(fs, 'rm', side_effect=mock_rm):
        with patch.object(VFSManager.get_instance(), 'get_fs', side_effect=mock_get_fs):
            worker.run()
            
    assert call_count == 2
    assert not fs.exists("/path/file.txt")
