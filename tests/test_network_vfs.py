"""
Tests for VFS network modules — URL parsing, connection manager, driver registry.
"""

import pytest

from atbcmder.vfs.base_network import VFSURL, parse_vfs_url, BaseNetworkVFS, RemoteEntry
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.registry import get_driver, list_schemes, create_driver


# ---------------------------------------------------------------------------
# URL parsing
# ---------------------------------------------------------------------------

class TestVFSURLParsing:
    def test_parse_sftp(self):
        url = parse_vfs_url("vfs://sftp://user@example.com:22/home/user/")
        assert url is not None
        assert url.scheme == "sftp"
        assert url.user == "user"
        assert url.host == "example.com"
        assert url.port == 22
        assert url.path == "/home/user/"

    def test_parse_ftp_anonymous(self):
        url = parse_vfs_url("vfs://ftp://anonymous@ftp.example.com/pub/")
        assert url is not None
        assert url.scheme == "ftp"
        assert url.user == "anonymous"
        assert url.host == "ftp.example.com"
        assert url.port == 0  # will default to 21 in driver
        assert url.path == "/pub/"

    def test_parse_with_password(self):
        url = parse_vfs_url("vfs://sftp://user:pass@host:22/path/")
        assert url is not None
        assert url.password == "pass"

    def test_parse_smb(self):
        url = parse_vfs_url("vfs://smb://user@server/share/")
        assert url is not None
        assert url.scheme == "smb"
        assert url.host == "server"

    def test_parse_webdav(self):
        url = parse_vfs_url("vfs://webdav://user@server:443/")
        assert url is not None
        assert url.scheme == "webdav"
        assert url.port == 443

    def test_parse_gdrive(self):
        url = parse_vfs_url("vfs://gdrive://user@/")
        assert url is not None
        assert url.scheme == "gdrive"

    def test_parse_not_vfs(self):
        url = parse_vfs_url("https://example.com/")
        assert url is None

    def test_parse_empty_path_defaults_to_root(self):
        url = parse_vfs_url("vfs://sftp://user@host")
        assert url is not None
        assert url.path == "/"

    def test_uri_roundtrip(self):
        original = "vfs://sftp://user@example.com:22/home/user/"
        url = parse_vfs_url(original)
        assert url is not None
        assert url.uri == original


# ---------------------------------------------------------------------------
# RemoteEntry
# ---------------------------------------------------------------------------

class TestRemoteEntry:
    def test_is_hidden(self):
        e = RemoteEntry(name=".hidden", path="/.hidden", is_dir=False)
        assert e.is_hidden is True
        e2 = RemoteEntry(name="visible.txt", path="/visible.txt", is_dir=False)
        assert e2.is_hidden is False


# ---------------------------------------------------------------------------
# Connection manager
# ---------------------------------------------------------------------------

class TestConnectionManager:
    def test_add_get_delete(self):
        mgr = ConnectionManager()
        mgr._connections.clear()  # ensure clean state
        conn = ConnectionConfig(label="test-sftp", scheme="sftp", host="example.com", port=22, user="test")
        assert mgr.add_connection(conn) is True
        assert mgr.get_connection("test-sftp") is not None
        assert mgr.delete_connection("test-sftp") is True
        assert mgr.get_connection("test-sftp") is None

    def test_duplicate_label_fails(self):
        mgr = ConnectionManager()
        mgr._connections.clear()
        conn = ConnectionConfig(label="dup", scheme="sftp", host="h")
        mgr.add_connection(conn)
        conn2 = ConnectionConfig(label="dup", scheme="ftp", host="h2")
        assert mgr.add_connection(conn2) is False
        mgr.delete_connection("dup")

    def test_update(self):
        mgr = ConnectionManager()
        mgr._connections.clear()
        conn = ConnectionConfig(label="upd", scheme="sftp", host="old")
        mgr.add_connection(conn)
        conn2 = ConnectionConfig(label="upd", scheme="sftp", host="new")
        assert mgr.update_connection("upd", conn2) is True
        assert mgr.get_connection("upd").host == "new"
        mgr.delete_connection("upd")

    def test_list_by_scheme(self):
        mgr = ConnectionManager()
        mgr._connections.clear()
        mgr.add_connection(ConnectionConfig(label="a", scheme="sftp", host="h1"))
        mgr.add_connection(ConnectionConfig(label="b", scheme="ftp", host="h2"))
        mgr.add_connection(ConnectionConfig(label="c", scheme="sftp", host="h3"))
        sftp_list = mgr.list_by_scheme("sftp")
        assert len(sftp_list) == 2
        mgr.delete_connection("a")
        mgr.delete_connection("b")
        mgr.delete_connection("c")

    def test_connection_uri(self):
        conn = ConnectionConfig(label="test", scheme="sftp", host="example.com", port=22, user="me", remote_path="/home/me/")
        assert conn.uri == "vfs://sftp://me@example.com:22/home/me/"


# ---------------------------------------------------------------------------
# Driver registry
# ---------------------------------------------------------------------------

class TestDriverRegistry:
    def test_schemes_registered(self):
        schemes = list_schemes()
        assert "sftp" in schemes
        assert "ftp" in schemes
        assert "smb" in schemes
        assert "webdav" in schemes
        assert "gdrive" in schemes

    def test_get_driver(self):
        driver = get_driver("sftp")
        assert driver is not None
        assert "SFTP" in driver.__name__ or "sftp" in driver.__name__.lower()

    def test_get_driver_unknown(self):
        assert get_driver("unknown") is None

    def test_create_driver_sftp(self):
        url = VFSURL(scheme="sftp", user="u", password="", host="h", port=22, path="/")
        driver = create_driver(url)
        assert driver is not None
        assert isinstance(driver, BaseNetworkVFS)
        assert driver.is_connected is False