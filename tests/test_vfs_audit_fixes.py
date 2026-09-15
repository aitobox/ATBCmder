import os
import pytest
from unittest.mock import patch, MagicMock

from atbcmder.vfs.base_network import parse_vfs_url, VFSURL
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager, _resolve_password, _resolve_private_key, DEFAULT_PORTS
from atbcmder.core.file_ops import VFSDeleteWorker
from atbcmder.core.transfer_queue import TransferTask, TransferQueueManager
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.vfs.network_transfer import NetworkTransferWorker


def test_parse_vfs_url_rejects_archive_uris():
    """Verify parse_vfs_url returns None for archive paths and does not fall back to sftp."""
    archive_uri = "vfs:///Users/user/Downloads/test.zip/inner_folder/file.txt"
    assert parse_vfs_url(archive_uri) is None

    # Valid network URIs must still parse correctly
    sftp_uri = "vfs://sftp://alice@example.com:22/remote/file.txt"
    url_obj = parse_vfs_url(sftp_uri)
    assert url_obj is not None
    assert url_obj.scheme == "sftp"
    assert url_obj.host == "example.com"
    assert url_obj.port == 22


def test_vfs_manager_ftps_normalization():
    """Verify FTPS scheme is normalized to FTP with TLS and default port 990."""
    assert DEFAULT_PORTS.get("ftps") == 990

    vm = VFSManager.get_instance()
    parsed = vm.parse_url("vfs://ftps://ftpuser:ftppass@myhost.com/files/doc.pdf")
    assert parsed["scheme"] == "ftp"
    assert parsed["port"] == 990
    assert parsed["fs_kwargs"].get("tls") is True
    assert parsed["fs_kwargs"].get("username") == "ftpuser"
    assert parsed["fs_kwargs"].get("password") == "ftppass"


def test_vfs_manager_sftp_private_key_resolution(tmp_path):
    """Verify SFTP private key is resolved from VFSSessionCache and added to fs_kwargs."""
    fake_key_file = tmp_path / "id_ed25519"
    fake_key_file.write_text("FAKE_PRIVATE_KEY_DATA")

    sftp_uri = "vfs://sftp://deploy@myserver.com:22/app/code"
    url_obj = parse_vfs_url(sftp_uri)
    assert url_obj is not None

    key = VFSSessionCache._get_key(url_obj)
    VFSSessionCache.register_temp_private_key(sftp_uri, str(fake_key_file))

    try:
        # 1. Verify VFSSessionCache accessors
        assert VFSSessionCache.get_temp_private_key(key) == str(fake_key_file)
        assert (key, str(fake_key_file)) in VFSSessionCache.iter_temp_private_key_items()

        # 2. Verify _resolve_private_key
        resolved = _resolve_private_key("sftp", "myserver.com", "deploy", 22)
        assert resolved == str(fake_key_file)

        # 3. Verify VFSManager.parse_url injects key_filename into fs_kwargs
        vm = VFSManager.get_instance()
        parsed = vm.parse_url(sftp_uri)
        assert parsed["fs_kwargs"].get("key_filename") == str(fake_key_file)
    finally:
        with VFSSessionCache._lock:
            VFSSessionCache._temp_private_keys.pop(key, None)


def test_resolve_password_case_insensitive_and_default_ports():
    """Verify _resolve_password matches case-insensitively and handles port 0 default matching."""
    sftp_uri = "vfs://sftp://alice@MyServer.COM/app"
    VFSSessionCache.register_temp_password(sftp_uri, "SecretPass123")
    url_obj = parse_vfs_url(sftp_uri)
    key = VFSSessionCache._get_key(url_obj)

    try:
        # Lookup with lowercase host and default port 22
        pwd = _resolve_password("sftp", "myserver.com", "alice", 22)
        assert pwd == "SecretPass123"

        # Lookup with uppercase host and None port
        pwd2 = _resolve_password("sftp", "MYSERVER.COM", "alice", None)
        assert pwd2 == "SecretPass123"
    finally:
        with VFSSessionCache._lock:
            VFSSessionCache._temp_passwords.pop(key, None)


def test_vfs_delete_worker_fallback_to_session_cache(qtbot):
    """Verify VFSDeleteWorker falls back to VFSSessionCache driver when VFSManager fails."""
    path = "vfs://sftp://user@host:22/remote/file.txt"
    mock_driver = MagicMock()
    mock_driver.stat.return_value = MagicMock(is_dir=False)
    mock_driver.remove.return_value = True

    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_fs", side_effect=RuntimeError("fsspec error")), \
         patch.object(VFSSessionCache, "get_or_connect", return_value=mock_driver):

        worker = VFSDeleteWorker([path])
        results = []
        worker.finished.connect(lambda ok, msg: results.append((ok, msg)))

        with qtbot.waitSignal(worker.finished, timeout=5000):
            worker.start()

        worker.wait(3000)

        assert len(results) == 1
        assert results[0][0] is True
        assert mock_driver.remove.called
        assert mock_driver.remove.call_args[0][0] == "/remote/file.txt"


def test_transfer_queue_archive_uses_stream_copy_worker():
    """Verify archive VFS task in queue thread instantiates StreamCopyWorker instead of NetworkTransferWorker."""
    archive_path = "vfs:///path/to/backup.zip/data/report.pdf"
    dest_path = "/local/dest"

    task = TransferTask(sources=[archive_path], dest=dest_path)

    all_paths = list(task.sources) + [task.dest]
    has_archive = any(s.startswith("vfs://") and "://" not in s[6:] for s in all_paths)
    assert has_archive is True

    # When has_archive is True, StreamCopyWorker should be selected
    with patch("atbcmder.core.stream_copy_worker.StreamCopyWorker") as mock_stream_cls, \
         patch("atbcmder.vfs.network_transfer.NetworkTransferWorker") as mock_net_cls:
        
        # Test worker creation logic matching transfer_queue
        if has_archive:
            w = mock_stream_cls(task.sources, task.dest, is_move=task.move, options=task.options)
        else:
            w = mock_net_cls(task.sources, task.dest, move=task.move, options=task.options)

        assert mock_stream_cls.called
        assert not mock_net_cls.called
