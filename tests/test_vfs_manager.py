"""
Unit tests for VFSManager.
"""

from unittest.mock import patch, MagicMock
import pytest
from fsspec.implementations.local import LocalFileSystem
from atbcmder.vfs.vfs_manager import VFSManager


@pytest.fixture(autouse=True)
def reset_vfs_manager():
    VFSManager.reset_instance()
    yield
    VFSManager.reset_instance()


def test_vfs_manager_singleton():
    mgr1 = VFSManager.get_instance()
    mgr2 = VFSManager.get_instance()
    assert mgr1 is mgr2


def test_local_path_parsing():
    mgr = VFSManager.get_instance()
    fs, clean_path = mgr.get_fs("/tmp/test_dir")
    assert isinstance(fs, LocalFileSystem)
    assert clean_path == "/tmp/test_dir"


def test_file_url_parsing():
    mgr = VFSManager.get_instance()
    fs, clean_path = mgr.get_fs("file:///tmp/test_dir")
    assert isinstance(fs, LocalFileSystem)
    assert clean_path == "/tmp/test_dir"


def test_vfs_sftp_url_parsing():
    mgr = VFSManager.get_instance()
    url = "vfs://sftp://user@example.com:22/home/user/docs"

    parsed = mgr.parse_url(url)
    assert parsed["scheme"] == "sftp"
    assert parsed["user"] == "user"
    assert parsed["host"] == "example.com"
    assert parsed["port"] == 22
    assert parsed["clean_path"] == "/home/user/docs"
    assert parsed["cache_key"] == "sftp://user@example.com:22"

    mock_fs = MagicMock()
    # SFTP uses the host-key-verifying subclass, not fsspec.filesystem (#117).
    with patch("atbcmder.vfs.sftp_fsspec.ATBSFTPFileSystem", return_value=mock_fs) as mock_fsspec:
        fs1, clean_path1 = mgr.get_fs(url)
        assert fs1 is mock_fs
        assert clean_path1 == "/home/user/docs"
        mock_fsspec.assert_called_once_with("example.com", port=22, username="user")

        # Second call should return cached fs instance without re-instantiating fsspec.filesystem
        fs2, clean_path2 = mgr.get_fs(url)
        assert fs2 is fs1
        assert clean_path2 == "/home/user/docs"
        assert mock_fsspec.call_count == 1


def test_vfs_smb_and_webdav_url_parsing():
    mgr = VFSManager.get_instance()
    
    smb_url = "vfs://smb://admin:secret@nas.local:445/share/files"
    parsed_smb = mgr.parse_url(smb_url)
    assert parsed_smb["scheme"] == "smb"
    assert parsed_smb["user"] == "admin"
    assert parsed_smb["password"] == "secret"
    assert parsed_smb["host"] == "nas.local"
    assert parsed_smb["port"] == 445
    assert parsed_smb["clean_path"] == "/share/files"
    assert parsed_smb["cache_key"] == "smb://admin@nas.local:445"

    webdav_url = "vfs://webdav://admin@192.168.100.112:5244/dav/kuake/Videos/"
    parsed_dav = mgr.parse_url(webdav_url)
    assert parsed_dav["scheme"] == "webdav"
    assert parsed_dav["user"] == "admin"
    assert parsed_dav["host"] == "192.168.100.112"
    assert parsed_dav["port"] == 5244
    assert parsed_dav["clean_path"] == "/dav/kuake/Videos/"
    assert parsed_dav["cache_key"] == "webdav://admin@192.168.100.112:5244"
    assert parsed_dav["fs_kwargs"]["base_url"] == "http://192.168.100.112:5244/"
    assert parsed_dav["fs_kwargs"]["trust_env"] is False


def test_webdav_fsspec_instantiation():
    mgr = VFSManager.get_instance()
    webdav_url = "vfs://webdav://admin@192.168.100.112:5244/dav/kuake/Videos/"
    mock_fs = MagicMock()
    with patch("fsspec.filesystem", return_value=mock_fs) as mock_fsspec:
        fs, clean_path = mgr.get_fs(webdav_url)
        assert fs is mock_fs
        assert clean_path == "/dav/kuake/Videos/"
        mock_fsspec.assert_called_once_with("webdav", base_url="http://192.168.100.112:5244/", auth=("admin", ""), trust_env=False)



def test_zip_url_parsing():
    mgr = VFSManager.get_instance()
    zip_url = "zip:///tmp/sample.zip!/docs/file.txt"
    parsed = mgr.parse_url(zip_url)
    assert parsed["scheme"] == "zip"
    assert parsed["archive_path"] == "/tmp/sample.zip"
    assert parsed["clean_path"] == "/docs/file.txt"
    assert parsed["cache_key"] == "zip:///tmp/sample.zip"

    mock_fs = MagicMock()
    with patch("fsspec.filesystem", return_value=mock_fs) as mock_fsspec:
        fs, clean_path = mgr.get_fs(zip_url)
        assert fs is mock_fs
        assert clean_path == "/docs/file.txt"
        mock_fsspec.assert_called_once_with("zip", fo="/tmp/sample.zip", skip_instance_cache=True)


def test_password_resolution():
    from atbcmder.vfs.session_cache import VFSSessionCache
    mgr = VFSManager.get_instance()
    smb_url = "vfs://smb://share@192.168.100.112:445/NASPool/temp"

    VFSSessionCache.register_temp_password(smb_url, "secret123")
    try:
        parsed = mgr.parse_url(smb_url)
        assert parsed["password"] == "secret123"
        assert parsed["fs_kwargs"]["password"] == "secret123"
    finally:
        # Use the public accessor method — no direct access to private _lock/_temp_passwords
        VFSSessionCache.register_temp_password(smb_url, "")  # clears to empty string


def test_clear_cache():
    mgr = VFSManager.get_instance()
    mock_fs = MagicMock()
    with patch("atbcmder.vfs.sftp_fsspec.ATBSFTPFileSystem", return_value=mock_fs):
        mgr.get_fs("vfs://sftp://user@example.com:22/home")
        assert len(mgr._fs_cache) == 1
        mgr.clear_cache()
        assert len(mgr._fs_cache) == 0
        mock_fs.close.assert_called_once()


# ---------------------------------------------------------------------------
# Regression test — Issue 4: join_vfs_uri preserves leading / in chained URIs
# ---------------------------------------------------------------------------

def test_join_vfs_uri_chained_preserves_slash():
    """Regression for Issue 4: join_vfs_uri must keep the leading / in the
    inner path of a zip://::sftp:// chain so fsspec resolves paths correctly.
    Without the fix, the path was lstrip'd, giving 'vfs://zip://sub::target'
    instead of 'vfs://zip:///sub::target'.
    """
    from atbcmder.vfs.vfs_manager import join_vfs_uri

    base = "vfs://zip://::sftp://host/archive.zip"
    result = join_vfs_uri(base, "subdir")
    # The inner path of the zip scheme must start with '/'
    inner = result[len("vfs://zip://"):]  # e.g. "/subdir::sftp://host/archive.zip"
    assert inner.startswith("/"), (
        f"join_vfs_uri inner path must start with '/'; got: {result!r}"
    )
    assert "subdir" in result
    assert "sftp://host/archive.zip" in result


def test_join_vfs_uri_chained_with_existing_path():
    """join_vfs_uri appends correctly when there is already an inner path."""
    from atbcmder.vfs.vfs_manager import join_vfs_uri

    base = "vfs://zip:///existing::sftp://host/archive.zip"
    result = join_vfs_uri(base, "child")
    assert "/existing/child" in result or "existing/child" in result
    assert "sftp://host/archive.zip" in result


def test_cloud_vfs_adapter_ls_raises_on_driver_error():
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter
    driver = MagicMock()
    driver.listdir.return_value = []
    driver.last_error = "Token expired or network error"
    adapter = CloudVFSAdapter(driver)

    with pytest.raises(OSError, match="Token expired or network error"):
        adapter.ls("/")


def test_cloud_vfs_adapter_invalidate_cache_delegates():
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter
    driver = MagicMock()
    adapter = CloudVFSAdapter(driver)
    adapter.invalidate_cache("/test")
    driver.invalidate_cache.assert_called_once_with("/test")


def test_vfs_manager_cloud_get_fs_raises_when_unconnected(monkeypatch):
    from atbcmder.vfs.session_cache import VFSSessionCache
    monkeypatch.setattr(VFSSessionCache, "get_or_connect", lambda uri: None)
    monkeypatch.setattr(VFSSessionCache, "last_error", "OAuth failed")

    mgr = VFSManager.get_instance()
    with pytest.raises(ConnectionError, match="OAuth failed"):
        mgr.get_fs("vfs://gdrive://test@gmail.com/")
