"""
Tests for WebDAV VFS driver.
"""

import pytest
pytest.importorskip("webdav3")
import os
import stat
import sys
from unittest.mock import MagicMock, patch

from atbcmder.vfs.webdav_vfs import WebDAVVFS
from atbcmder.vfs.base_network import VFSURL

mock_client_class_mock = MagicMock()
mock_webdav3 = MagicMock()
mock_webdav3.Client = mock_client_class_mock


@pytest.fixture(autouse=True)
def _mock_webdav3_module():
    """Patch webdav3 only while tests in this module run so other test modules can use real webdav3."""
    with patch.dict(sys.modules, {"webdav3": mock_webdav3, "webdav3.client": mock_webdav3}):
        yield


@pytest.fixture
def mock_client_class():
    mock_client_class_mock.reset_mock()
    return mock_client_class_mock

@pytest.fixture
def mock_client(mock_client_class):
    client_instance = MagicMock()
    mock_client_class.return_value = client_instance
    return client_instance


@pytest.fixture
def webdav_vfs(mock_client):
    url = VFSURL(
        scheme="webdav",
        user="testuser",
        password="testpassword",
        host="dav.example.com",
        port=80,
        path="/"
    )
    vfs = WebDAVVFS(url, verify_ssl=False)
    vfs.connect()
    return vfs


def test_connect(mock_client_class, mock_client):
    url = VFSURL(
        scheme="webdavs",
        user="testuser@example.com",
        password="testpassword",
        host="dav.example.com",
        port=443,
        path="/"
    )
    vfs = WebDAVVFS(url)
    assert vfs.connect() is True
    assert vfs.is_connected is True
    
    # Check that Client was initialized with correct options
    options = mock_client_class.call_args[0][0]
    assert options['webdav_hostname'] == 'https://dav.example.com:443'
    assert options['webdav_login'] == 'testuser@example.com'
    assert options['webdav_password'] == 'testpassword'
    
    # Check that client check was called
    mock_client.check.assert_called_once()


def test_listdir(webdav_vfs, mock_client):
    mock_client.list.return_value = [
        {
            "name": "/remote/dir/",
            "isdir": True,
            "size": "0",
            "modified": "Mon, 12 Jan 2015 12:00:00 GMT",
            "path": "/remote/dir/"
        },
        {
            "name": "file.txt",
            "isdir": False,
            "size": "1024",
            "modified": "Mon, 12 Jan 2015 12:00:00 GMT",
            "path": "/remote/dir/file.txt"
        },
        {
            "name": "subdir",
            "isdir": "True",
            "size": "0",
            "modified": "Mon, 12 Jan 2015 12:00:00 GMT",
            "path": "/remote/dir/subdir/"
        }
    ]
    
    entries = webdav_vfs.listdir("/remote/dir")
    
    assert len(entries) == 2
    
    assert entries[0].name == "file.txt"
    assert entries[0].is_dir is False
    assert entries[0].size == 1024
    assert entries[0].mtime == 1421064000.0
    
    assert entries[1].name == "subdir"
    assert entries[1].is_dir is True


def test_stat(webdav_vfs, mock_client):
    mock_client.info.return_value = {
        "name": "file.txt",
        "isdir": False,
        "size": "2048",
        "modified": "Mon, 12 Jan 2015 12:00:00 GMT",
        "path": "/remote/file.txt"
    }
    
    entry = webdav_vfs.stat("/remote/file.txt")
    assert entry is not None
    assert entry.name == "file.txt"
    assert entry.size == 2048
    assert entry.is_dir is False
    assert entry.mtime == 1421064000.0


def test_download_upload(webdav_vfs, mock_client):
    assert webdav_vfs.download("/remote/f.txt", "/local/f.txt") is True
    mock_client.download_sync.assert_called_with("/remote/f.txt", "/local/f.txt")
    
    assert webdav_vfs.upload("/local/f.txt", "/remote/f.txt") is True
    mock_client.upload_sync.assert_called_with("/remote/f.txt", "/local/f.txt")


def test_remove_rmdir(webdav_vfs, mock_client):
    assert webdav_vfs.remove("/remote/f.txt") is True
    mock_client.clean.assert_called_with("/remote/f.txt")
    
    assert webdav_vfs.rmdir("/remote/dir") is True
    mock_client.clean.assert_called_with("/remote/dir")


def test_mkdir(webdav_vfs, mock_client):
    assert webdav_vfs.mkdir("/remote/newdir") is True
    mock_client.mkdir.assert_called_with("/remote/newdir")


def test_rename(webdav_vfs, mock_client):
    assert webdav_vfs.rename("/remote/f1.txt", "/remote/f2.txt") is True
    mock_client.move.assert_called_with(remote_path_from="/remote/f1.txt", remote_path_to="/remote/f2.txt")


# ---------------------------------------------------------------------------
# Regression test — Issue 8: WebDAV connect failure resets _connected to False
# ---------------------------------------------------------------------------

def test_connect_failure_resets_connected_state(mock_client_class):
    """Regression for Issue 8: if connect() raises internally, _connected must
    be reset to False by the error handler so is_connected returns False.
    Without the fix, _connected could stay True from a previous call.
    """
    url = VFSURL(
        scheme="webdav",
        user="user",
        password="pw",
        host="dav.example.com",
        port=80,
        path="/"
    )
    vfs = WebDAVVFS(url)

    # First successful connect (sets _connected = True)
    good_client = MagicMock()
    mock_client_class.return_value = good_client
    assert vfs.connect() is True
    assert vfs.is_connected is True

    # Now simulate a re-connect where Client.__init__ succeeds but check() raises
    bad_client = MagicMock()
    bad_client.check.side_effect = Exception("Network error")
    bad_client.list.side_effect = Exception("Network error")
    mock_client_class.return_value = bad_client

    result = vfs.connect()
    # connect() should return False and _connected must be False
    assert result is False
    assert vfs.is_connected is False, (
        "_connected must be False after a failed connect(); "
        "the _handle_webdav_errors decorator must call self.close()"
    )


def test_webdav_default_port_uses_http_not_https(mock_client_class, mock_client):
    """vfs://webdav://dav.example.com/ without port should default to port 80 and HTTP (not HTTPS)."""
    url = VFSURL(
        scheme="webdav",
        user="testuser",
        password="testpassword",
        host="dav.example.com",
        port=0,
        path="/"
    )
    vfs = WebDAVVFS(url)
    assert vfs._port == 80
    assert vfs.connect() is True
    options = mock_client_class.call_args[0][0]
    assert options['webdav_hostname'].startswith("http://")
    assert "https://" not in options['webdav_hostname']


def test_webdavs_default_port_uses_https(mock_client_class, mock_client):
    """vfs://webdavs://dav.example.com/ without port should default to port 443 and HTTPS."""
    url = VFSURL(
        scheme="webdavs",
        user="testuser",
        password="testpassword",
        host="dav.example.com",
        port=0,
        path="/"
    )
    vfs = WebDAVVFS(url)
    assert vfs._port == 443
    assert vfs.connect() is True
    options = mock_client_class.call_args[0][0]
    assert options['webdav_hostname'].startswith("https://")


def test_connect_disables_per_operation_head_checks_after_verify(mock_client_class, mock_client):
    """After connect() verifies reachability, disable_check is enabled to avoid HEAD 403 on files."""
    mock_client.webdav.disable_check = False
    url = VFSURL("webdav", "admin", "secret", "192.168.100.112", 5244, "/dav")
    vfs = WebDAVVFS(url, password="secret")

    assert vfs.connect() is True
    mock_client.check.assert_called_once()
    assert mock_client.webdav.disable_check is True


def test_streaming_download_and_upload_pass_auth_and_leading_slash_quoted_url(tmp_path):
    """Streaming download/upload must preserve the leading '/' for get_url, percent-encode, and send auth."""
    url = VFSURL("webdav", "admin", "secret", "192.168.100.112", 5244, "/dav")
    vfs = WebDAVVFS(url, password="secret")
    vfs._connected = True

    mock_client = MagicMock()
    # Mirror real webdavclient3.Client.get_url: "{hostname}{root}{path}" with no extra slash
    mock_client.get_url.side_effect = lambda rel: f"http://192.168.100.112:5244/dav{rel}"

    resp_get = MagicMock()
    resp_get.status_code = 200
    resp_get.headers = {"Content-Length": "4"}
    resp_get.iter_content.return_value = [b"data"]

    resp_put = MagicMock()
    resp_put.status_code = 201
    mock_client.session.request.side_effect = [resp_get, resp_put]
    vfs._client = mock_client

    dl_file = tmp_path / "out.bin"
    assert vfs.download("/dav/my dir/file #1.zip", str(dl_file), progress_callback=lambda a, b: None) is True
    get_call = mock_client.session.request.call_args_list[0]
    assert get_call.args[0] == "GET"
    assert get_call.args[1] == "http://192.168.100.112:5244/dav/my%20dir/file%20%231.zip"
    assert get_call.kwargs["auth"] == ("admin", "secret")

    ul_file = tmp_path / "in.bin"
    ul_file.write_bytes(b"hello")
    assert vfs.upload(str(ul_file), "/dav/my dir/up #2.zip", progress_callback=lambda a, b: None) is True
    put_call = mock_client.session.request.call_args_list[1]
    assert put_call.args[0] == "PUT"
    assert put_call.args[1] == "http://192.168.100.112:5244/dav/my%20dir/up%20%232.zip"
    assert put_call.kwargs["auth"] == ("admin", "secret")


def test_makedirs_walks_relative_to_remote_root():
    """makedirs must not stat or mkdir segments above _remote_root."""
    url = VFSURL("webdav", "admin", "secret", "dav.example.com", 443, "/remote.php/dav/files/admin")
    vfs = WebDAVVFS(url, password="secret")
    vfs._connected = True
    vfs._client = MagicMock()

    stat_calls: list[str] = []
    mkdir_calls: list[str] = []

    vfs.stat = lambda p: (stat_calls.append(p), None)[1]  # type: ignore[method-assign]
    vfs.mkdir = lambda p: (mkdir_calls.append(p), True)[1]  # type: ignore[method-assign]

    assert vfs.makedirs("/remote.php/dav/files/admin/a/b") is True
    assert stat_calls == [
        "/remote.php/dav/files/admin/a",
        "/remote.php/dav/files/admin/a/b",
    ]
    assert mkdir_calls == [
        "/remote.php/dav/files/admin/a",
        "/remote.php/dav/files/admin/a/b",
    ]

