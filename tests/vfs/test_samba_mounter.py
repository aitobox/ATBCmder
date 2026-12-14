import os
import shutil
import tempfile
from unittest.mock import patch, MagicMock
import pytest

from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.samba_mounter import SambaMounter

from tests._platform import pretend_platform


@pytest.fixture(autouse=True)
def _macos_smb_mount(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests cover the macOS mount_smbfs path; pin it on Linux hosts too."""
    pretend_platform(monkeypatch, "darwin")


@pytest.fixture
def mock_subprocess_run(mock_ismount):
    with patch('subprocess.run') as mock_run:
        def side_effect(*args, **kwargs):
            mock_result = MagicMock()
            mock_result.returncode = 0
            mock_result.stdout = ""
            mock_result.stderr = ""
            if args and isinstance(args[0], list):
                if args[0][0] == 'umount':
                    mock_ismount.return_value = False
            return mock_result
        mock_run.side_effect = side_effect
        yield mock_run

@pytest.fixture
def mock_ismount():
    with patch('os.path.ismount') as mock_is_mount:
        mock_is_mount.return_value = True
        yield mock_is_mount

@pytest.fixture
def base_mount_dir():
    target_dir = os.path.abspath("src/atbcmder/tests/")
    if not os.path.exists(target_dir):
        os.makedirs(target_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target_dir) as base_dir:
        yield base_dir

def test_samba_mounter_connect(mock_subprocess_run, mock_ismount, base_mount_dir):
    url = VFSURL("smb", "user", "pass", "server", 0, "/share/folder")
    
    mounter = SambaMounter(url, base_mount_dir=base_mount_dir)
    
    # Test connection
    assert mounter.connect() is True
    assert mounter.is_connected is True
    
    # Verify mount_smbfs command
    smb_calls = [c for c in mock_subprocess_run.call_args_list if c[0][0][0] == 'mount_smbfs']
    assert len(smb_calls) == 1
    args, kwargs = smb_calls[0]
    cmd = args[0]
    
    assert cmd[0] == "mount_smbfs"
    assert cmd[1] == "//user@server/share"
    
    # Password should be passed via stdin
    stdin_input = kwargs.get('input')
    assert stdin_input == b"pass\n"
    assert cmd[2] == mounter.local_mount_path
    assert "shell=True" not in kwargs or not kwargs.get("shell")
    
    # Test close
    mock_subprocess_run.reset_mock()
    old_mount_path = mounter.local_mount_path
    mounter.close()
    
    # Verify umount
    mock_subprocess_run.assert_called_once()
    args, kwargs = mock_subprocess_run.call_args
    cmd = args[0]
    
    assert cmd[0] == "umount"
    assert cmd[1] == old_mount_path
    assert kwargs.get("stdin") is not None
    assert not os.path.exists(old_mount_path) # Directory should be removed since mock_ismount became False

def test_samba_mounter_no_password(mock_subprocess_run, mock_ismount, base_mount_dir):
    url = VFSURL("smb", "user", "", "server", 0, "/share")
    mounter = SambaMounter(url, base_mount_dir=base_mount_dir)
    assert mounter.connect() is True
    
    args, _ = mock_subprocess_run.call_args
    cmd = args[0]
    assert cmd[1] == "//user@server/share"
    mounter.close()

def test_samba_mounter_custom_port(mock_subprocess_run, mock_ismount, base_mount_dir):
    url = VFSURL("smb", "", "", "server", 1445, "/share")
    mounter = SambaMounter(url, base_mount_dir=base_mount_dir)
    assert mounter.connect() is True
    
    args, _ = mock_subprocess_run.call_args
    cmd = args[0]
    assert cmd[1] == "//server:1445/share"
    mounter.close()

def test_samba_mounter_fs_ops(mock_subprocess_run, mock_ismount, base_mount_dir):
    url = VFSURL("smb", "", "", "server", 0, "/share")
    mounter = SambaMounter(url, base_mount_dir=base_mount_dir)
    mounter.connect()
    
    # Create a real file in the local_mount_path to simulate a mounted file
    local_dir = mounter.local_mount_path
    test_file = os.path.join(local_dir, "test.txt")
    with open(test_file, "w") as f:
        f.write("hello")
        
    # Test stat
    entry = mounter.stat("/share/test.txt")
    assert entry is not None
    assert entry.name == "test.txt"
    assert not entry.is_dir
    
    # Test listdir
    entries = mounter.listdir("/share")
    assert len(entries) == 1
    assert entries[0].name == "test.txt"
    
    # Test mkdir
    assert mounter.mkdir("/share/new_dir") is True
    assert os.path.isdir(os.path.join(local_dir, "new_dir"))
    
    # Test rename
    assert mounter.rename("/share/test.txt", "/share/renamed.txt") is True
    assert not os.path.exists(test_file)
    assert os.path.exists(os.path.join(local_dir, "renamed.txt"))
    
    # Test rmdir
    assert mounter.rmdir("/share/new_dir") is True
    assert not os.path.exists(os.path.join(local_dir, "new_dir"))

    # Test upload
    upload_src = os.path.join(base_mount_dir, "upload.txt")
    with open(upload_src, "w") as f:
        f.write("upload")
    assert mounter.upload(upload_src, "/share/uploaded.txt") is True
    assert os.path.exists(os.path.join(local_dir, "uploaded.txt"))

    # Test download
    download_dest = os.path.join(base_mount_dir, "download.txt")
    assert mounter.download("/share/uploaded.txt", download_dest) is True
    assert os.path.exists(download_dest)
    with open(download_dest, "r") as f:
        assert f.read() == "upload"
    
    # Test remove
    assert mounter.remove("/share/renamed.txt") is True
    assert not os.path.exists(os.path.join(local_dir, "renamed.txt"))
    mounter.close()

def test_samba_mounter_connect_fail(mock_subprocess_run, mock_ismount, base_mount_dir):
    url = VFSURL("smb", "user", "pass", "server", 0, "/share/folder")
    mounter = SambaMounter(url, base_mount_dir=base_mount_dir)
    
    mock_run = mock_subprocess_run
    mock_result = MagicMock()
    mock_result.returncode = 1
    
    def side_effect(*args, **kwargs):
        if args and isinstance(args[0], list) and args[0][0] == 'umount':
            mock_ismount.return_value = False
            mock_res = MagicMock()
            mock_res.returncode = 0
            return mock_res
        return mock_result
        
    mock_run.side_effect = side_effect
    
    # Test connection fails when subprocess returns non-zero
    assert mounter.connect() is False
    assert mounter.is_connected is False
    assert mounter.local_mount_path is None
    
    # Make sure we can handle exception in subprocess.run
    mock_run.side_effect = Exception("failed")
    assert mounter.connect() is False
    assert mounter.local_mount_path is None

def test_samba_mounter_umount_fail(mock_subprocess_run, mock_ismount, base_mount_dir):
    url = VFSURL("smb", "user", "pass", "server", 0, "/share/folder")
    mounter = SambaMounter(url, base_mount_dir=base_mount_dir)
    
    # Connect successfully first
    assert mounter.connect() is True
    assert mounter.is_connected is True
    local_path = mounter.local_mount_path
    
    # Now configure umount to fail
    mock_run = mock_subprocess_run
    mock_result = MagicMock()
    mock_result.returncode = 1
    
    def side_effect(*args, **kwargs):
        return mock_result
        
    mock_run.side_effect = side_effect
    
    # And mock_ismount to return True (meaning it is still mounted)
    mock_ismount.return_value = True
    
    mounter.close()
    
    # Should still have connected status if it couldn't unmount
    assert mounter.is_connected is True
    assert os.path.exists(local_path)
    
    # Now configure umount to fail but ismount returns False (it unmounted somehow but returned error)
    mock_ismount.return_value = False
    mounter.close()
    
    assert mounter.is_connected is False
    assert mounter.local_mount_path is None
    assert not os.path.exists(local_path)
