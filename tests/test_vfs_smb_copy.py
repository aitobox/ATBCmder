import os
import pytest
from unittest.mock import patch, MagicMock

from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.samba_mounter import SambaMounter
from atbcmder.vfs.base_network import parse_vfs_url
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from PySide6.QtWidgets import QApplication
from fsspec.implementations.local import LocalFileSystem


@pytest.fixture(autouse=True)
def clean_vfs():
    """Ensure VFSManager state is reset before and after each test."""
    VFSManager.reset_instance()
    yield
    VFSManager.reset_instance()


def test_vfs_manager_smb_bridges_to_samba_mounter(tmp_path):
    """Verify that VFSManager.get_fs on an SMB URI resolves to LocalFileSystem and local mount path."""
    smb_mount_dir = tmp_path / "smb_mount"
    smb_mount_dir.mkdir()
    sample_file = smb_mount_dir / "work" / "resource" / "song.mp3"
    sample_file.parent.mkdir(parents=True)
    sample_file.write_bytes(b"MP3_DATA_12345")

    uri = "vfs://smb://share@192.168.100.112:445/NASPool/work/resource/song.mp3"
    url_obj = parse_vfs_url(uri)
    driver = SambaMounter(url_obj)
    driver.local_mount_path = str(smb_mount_dir)
    driver._connected = True
    driver._password = "secret_password"

    with patch.object(VFSSessionCache, "get_or_connect", return_value=driver):
        vm = VFSManager.get_instance()
        fs, clean_path = vm.get_fs(uri)

        assert isinstance(fs, LocalFileSystem)
        assert clean_path == str(sample_file)
        assert os.path.exists(clean_path)
        assert open(clean_path, "rb").read() == b"MP3_DATA_12345"


def test_vfs_session_cache_get_driver_password():
    """Verify get_driver_password correctly retrieves driver._password or driver._url.password."""
    uri = "vfs://smb://share@192.168.100.112:445/NASPool"
    url_obj = parse_vfs_url(uri)
    driver = SambaMounter(url_obj)
    driver._password = "my_samba_pass"

    key = VFSSessionCache._get_key(url_obj)
    with VFSSessionCache._lock:
        VFSSessionCache._sessions[key] = driver

    try:
        assert VFSSessionCache.get_driver_password(key) == "my_samba_pass"
    finally:
        with VFSSessionCache._lock:
            VFSSessionCache._sessions.pop(key, None)


def test_stream_copy_worker_from_samba(tmp_path, qtbot):
    """Verify StreamCopyWorker copies an SMB file to a local destination using the local mount bridge."""
    smb_mount_dir = tmp_path / "mounted_nas"
    smb_mount_dir.mkdir()
    remote_song = smb_mount_dir / "musics" / "track1.mp3"
    remote_song.parent.mkdir(parents=True)
    remote_song.write_bytes(b"AUDIO_STREAM_CONTENT")

    local_dest_dir = tmp_path / "Downloads"
    local_dest_dir.mkdir()

    uri = "vfs://smb://share@192.168.100.112:445/NASPool/musics/track1.mp3"
    url_obj = parse_vfs_url(uri)
    driver = SambaMounter(url_obj)
    driver.local_mount_path = str(smb_mount_dir)
    driver._connected = True

    with patch.object(VFSSessionCache, "get_or_connect", return_value=driver):
        worker = StreamCopyWorker([uri], str(local_dest_dir), is_move=False)

        results = []
        worker.operation_completed.connect(lambda ok, msg: results.append((ok, msg)))

        with qtbot.waitSignal(worker.operation_completed, timeout=10000):
            worker.start()

        worker.wait(5000)
        QApplication.processEvents()

        assert len(results) == 1
        assert results[0][0] is True
        dest_file = local_dest_dir / "track1.mp3"
        assert dest_file.exists()
        assert dest_file.read_bytes() == b"AUDIO_STREAM_CONTENT"
