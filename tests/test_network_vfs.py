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


# ---------------------------------------------------------------------------
# Regression tests — Issue 1: VFSSessionCache uses cm.get_password(label)
# ---------------------------------------------------------------------------

class TestSessionCachePasswordResolution:
    """Regression for Issue 1: session_cache.get_or_connect() must retrieve
    passwords from keyring via cm.get_password(label), not from conn.password
    (which is intentionally always empty in ConnectionConfig after loading).
    """

    def test_get_or_connect_reads_password_from_keyring(self, tmp_path, monkeypatch):
        from unittest.mock import MagicMock, patch
        from atbcmder.vfs.session_cache import _VFSSessionCache
        from atbcmder.vfs.base_network import VFSURL

        cache = _VFSSessionCache()

        url_obj_captured = []

        def fake_create_driver(url_obj, **kwargs):
            url_obj_captured.append(url_obj)
            driver = MagicMock()
            driver.is_connected = True
            driver.connect.return_value = True
            return driver

        fake_conn = MagicMock()
        fake_conn.scheme = "sftp"
        fake_conn.host = "host.example.com"
        fake_conn.user = "alice"
        fake_conn.port = 22

        fake_cm = MagicMock()
        fake_cm.list_connections.return_value = [fake_conn]
        # get_password() returns the real secret from keyring
        fake_cm.get_password.return_value = "keyring_secret"

        # ConnectionManager is lazily imported inside get_or_connect — patch it
        # at its definition module so the local `from ... import` picks up the mock.
        with patch("atbcmder.vfs.session_cache.create_driver", side_effect=fake_create_driver), \
             patch("atbcmder.vfs.connection_manager.ConnectionManager", return_value=fake_cm):
            result = cache.get_or_connect("vfs://sftp://alice@host.example.com:22/home")

        # Verify password was resolved via get_password(), not conn.password
        assert url_obj_captured, "create_driver was not called"
        resolved_url = url_obj_captured[0]
        # get_password must have been called (proves we used the keyring path)
        fake_cm.get_password.assert_called_once()
        assert resolved_url.password == "keyring_secret"

    def test_get_or_connect_skips_empty_keyring_password(self, tmp_path, monkeypatch):
        """When get_password returns '' the cache should still attempt to connect
        (just without a password), rather than breaking."""
        from unittest.mock import MagicMock, patch
        from atbcmder.vfs.session_cache import _VFSSessionCache

        cache = _VFSSessionCache()
        connected_without_pw = []

        def fake_create_driver(url_obj, **kwargs):
            connected_without_pw.append(url_obj.password)
            driver = MagicMock()
            driver.is_connected = True
            driver.connect.return_value = True
            return driver

        fake_conn = MagicMock()
        fake_conn.scheme = "sftp"
        fake_conn.host = "host.example.com"
        fake_conn.user = "alice"
        fake_conn.port = 22

        fake_cm = MagicMock()
        fake_cm.list_connections.return_value = [fake_conn]
        fake_cm.get_password.return_value = ""  # nothing in keyring

        with patch("atbcmder.vfs.session_cache.create_driver", side_effect=fake_create_driver), \
             patch("atbcmder.vfs.connection_manager.ConnectionManager", return_value=fake_cm):
            cache.get_or_connect("vfs://sftp://alice@host.example.com:22/home")

        # Should still have attempted connection (with empty password)
        assert connected_without_pw == [""]

    def test_get_or_connect_reads_private_key_from_saved_connection(self):
        """Saved connection's private_key should be injected into url_obj and passed to create_driver."""
        from unittest.mock import MagicMock, patch
        from atbcmder.vfs.session_cache import _VFSSessionCache

        cache = _VFSSessionCache()
        captured_kwargs = {}
        captured_url_objs = []

        def fake_create_driver(url_obj, **kwargs):
            captured_url_objs.append(url_obj)
            captured_kwargs.update(kwargs)
            driver = MagicMock()
            driver.is_connected = True
            driver.connect.return_value = True
            return driver

        fake_conn = MagicMock()
        fake_conn.scheme = "sftp"
        fake_conn.host = "sftp.example.com"
        fake_conn.user = "bob"
        fake_conn.port = 22
        fake_conn.private_key = "/Users/test/.ssh/id_ed25519"

        fake_cm = MagicMock()
        fake_cm.list_connections.return_value = [fake_conn]
        fake_cm.get_password.return_value = ""

        with patch("atbcmder.vfs.session_cache.create_driver", side_effect=fake_create_driver), \
             patch("atbcmder.vfs.connection_manager.ConnectionManager", return_value=fake_cm):
            cache.get_or_connect("vfs://sftp://bob@sftp.example.com:22/files")

        assert captured_url_objs, "create_driver was not called"
        assert captured_url_objs[0].private_key == "/Users/test/.ssh/id_ed25519"
        assert captured_kwargs.get("private_key") == "/Users/test/.ssh/id_ed25519"

    def test_temp_private_key_registration_and_retrieval(self):
        """Temporary private key registered via register_temp_private_key should be used in get_or_connect."""
        from unittest.mock import MagicMock, patch
        from atbcmder.vfs.session_cache import _VFSSessionCache

        cache = _VFSSessionCache()
        captured_kwargs = {}

        def fake_create_driver(url_obj, **kwargs):
            captured_kwargs.update(kwargs)
            driver = MagicMock()
            driver.is_connected = True
            driver.connect.return_value = True
            return driver

        cache.register_temp_private_key("vfs://sftp://tempuser@test.org:22/", "/tmp/temp_key")

        with patch("atbcmder.vfs.session_cache.create_driver", side_effect=fake_create_driver):
            cache.get_or_connect("vfs://sftp://tempuser@test.org:22/data")

        assert captured_kwargs.get("private_key") == "/tmp/temp_key"


class TestVFSCacheSync:
    """Verify VFSSessionCache synchronizes eviction with VFSManager."""

    def test_disconnect_evicts_from_vfs_manager(self):
        from unittest.mock import MagicMock, patch
        from atbcmder.vfs.session_cache import _VFSSessionCache

        cache = _VFSSessionCache()
        mock_driver = MagicMock()
        mock_driver.is_connected = True
        cache._sessions["sftp://alice@host.com:22"] = mock_driver

        mock_vm = MagicMock()
        with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance", return_value=mock_vm):
            cache.disconnect("vfs://sftp://alice@host.com:22/home")

        assert mock_driver.close.called
        mock_vm.remove_from_cache.assert_called_once_with("vfs://sftp://alice@host.com:22/home", _from_session=True)
        mock_vm.close_archives_backed_by.assert_called_once_with("vfs://sftp://alice@host.com:22/home")

    def test_close_all_clears_vfs_manager(self):
        from unittest.mock import MagicMock, patch
        from atbcmder.vfs.session_cache import _VFSSessionCache

        cache = _VFSSessionCache()
        mock_driver = MagicMock()
        cache._sessions["ftp://test@host.com:21"] = mock_driver

        mock_vm = MagicMock()
        with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance", return_value=mock_vm):
            cache.close_all()

        assert mock_driver.close.called
        mock_vm.clear_cache.assert_called_once()


class TestDefaultPorts:
    """Verify default network ports configuration."""

    def test_webdav_default_port_is_80_and_webdavs_is_443(self):
        from atbcmder.vfs.base_network import BaseNetworkVFS
        assert BaseNetworkVFS.DEFAULT_PORTS["webdav"] == 80
        assert BaseNetworkVFS.DEFAULT_PORTS["webdavs"] == 443