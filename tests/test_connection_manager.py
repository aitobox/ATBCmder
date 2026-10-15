import json
import pytest
from unittest.mock import patch, MagicMock

from atbcmder.vfs.connection_manager import ConnectionManager, ConnectionConfig
from atbcmder.vfs.vfs_config import VFSConfig

@pytest.fixture
def mock_vfs_config():
    with patch("atbcmder.vfs.connection_manager.VFSConfig") as mock_cfg_cls:
        mock_cfg = MagicMock()
        mock_cfg_cls.return_value = mock_cfg
        mock_cfg.get_connections.return_value = []
        yield mock_cfg

def test_connection_manager_crud(mock_vfs_config):
    mgr = ConnectionManager()
    
    # Initially empty
    assert len(mgr.list_connections()) == 0
    
    # Add
    conn = ConnectionConfig(
        label="MyFTP",
        scheme="ftp",
        host="ftp.example.com",
        user="testuser",
        password="secretpassword"
    )
    assert mgr.add_connection(conn)
    assert len(mgr.list_connections()) == 1
    
    # Should not add duplicate label
    assert not mgr.add_connection(conn)
    
    # Get
    c = mgr.get_connection("MyFTP")
    assert c is not None
    assert c.host == "ftp.example.com"
    
    # Update
    c.host = "new.ftp.example.com"
    assert mgr.update_connection("MyFTP", c)
    c2 = mgr.get_connection("MyFTP")
    assert c2.host == "new.ftp.example.com"
    
    # List by scheme
    sftp_conn = ConnectionConfig(label="MySFTP", scheme="sftp", host="sftp.example.com")
    mgr.add_connection(sftp_conn)
    
    ftp_list = mgr.list_by_scheme("ftp")
    assert len(ftp_list) == 1
    assert ftp_list[0].label == "MyFTP"
    
    sftp_list = mgr.list_by_scheme("sftp")
    assert len(sftp_list) == 1
    assert sftp_list[0].label == "MySFTP"
    
    # Delete
    assert mgr.delete_connection("MyFTP")
    assert len(mgr.list_connections()) == 1
    assert mgr.get_connection("MyFTP") is None
    
    # Iteration and length
    assert len(mgr) == 1
    assert list(mgr)[0].label == "MySFTP"

def test_connection_manager_persistence(mock_vfs_config):
    # Setup the mock to return a pre-existing connection
    saved_data = [
        {
            "label": "SavedConn",
            "scheme": "webdav",
            "host": "dav.example.com",
            "port": 443,
            "user": "user",
            "remote_path": "/webdav",
            "save_password": False
        }
    ]
    mock_vfs_config.get_connections.return_value = saved_data
    
    mgr = ConnectionManager()
    
    # Verify load
    assert mock_vfs_config.load.called
    assert len(mgr) == 1
    c = mgr.get_connection("SavedConn")
    assert c.scheme == "webdav"
    assert c.host == "dav.example.com"
    
    # Verify save
    conn2 = ConnectionConfig(label="NewConn", scheme="smb", host="smb.local")
    mgr.add_connection(conn2)
    
    assert mock_vfs_config.set_connections.called
    args, kwargs = mock_vfs_config.set_connections.call_args
    saved_list = args[0]
    
    assert len(saved_list) == 2
    assert saved_list[0]["label"] == "SavedConn"
    assert saved_list[1]["label"] == "NewConn"
    assert saved_list[1]["scheme"] == "smb"
    assert saved_list[1].get("password", "") == ""  # Password should be wiped from xml config
    assert saved_list[1].get("custom_client_id", "") == ""  # Client ID should be wiped from xml config
    assert saved_list[1].get("custom_client_secret", "") == ""  # Client secret should be wiped from xml config
    assert mock_vfs_config.save.called


def test_cloud_credentials_saved_to_keyring_and_wiped_from_xml(mock_vfs_config, monkeypatch):
    """Verify that custom_client_id and custom_client_secret are stored in VFS_Passwords_JSON in keyring, not in XML."""
    fake_keyring: dict[str, str] = {}
    monkeypatch.setattr("keyring.get_password", lambda service, user: fake_keyring.get(f"{service}:{user}"))
    monkeypatch.setattr("keyring.set_password", lambda service, user, pwd: fake_keyring.update({f"{service}:{user}": pwd}))
    monkeypatch.setattr("keyring.delete_password", lambda service, user: fake_keyring.pop(f"{service}:{user}", None))

    mgr = ConnectionManager()
    conn = ConnectionConfig(
        label="MyGDrive",
        scheme="gdrive",
        user="user@gmail.com",
        custom_client_id="my_gdrive_client_id_123",
        custom_client_secret="my_gdrive_client_secret_456",
    )
    assert mgr.add_connection(conn)

    # 1. XML output should NOT contain plaintext client_id or client_secret
    assert mock_vfs_config.set_connections.called
    saved_list = mock_vfs_config.set_connections.call_args[0][0]
    saved_conn = next(c for c in saved_list if c["label"] == "MyGDrive")
    assert saved_conn.get("custom_client_id", "") == ""
    assert saved_conn.get("custom_client_secret", "") == ""
    assert saved_conn.get("password", "") == ""

    # 2. Keyring should contain the credentials in VFS_Passwords_JSON
    raw_json = fake_keyring.get("ATBCmder_VFS:VFS_Passwords_JSON")
    assert raw_json is not None
    data = json.loads(raw_json)
    assert "MyGDrive" in data
    assert data["MyGDrive"]["client_id"] == "my_gdrive_client_id_123"
    assert data["MyGDrive"]["client_secret"] == "my_gdrive_client_secret_456"

    # 3. get_client_credentials retrieves them
    cid, sec = mgr.get_client_credentials("MyGDrive")
    assert cid == "my_gdrive_client_id_123"
    assert sec == "my_gdrive_client_secret_456"

    # 4. Deleting connection cleans them up from keyring
    assert mgr.delete_connection("MyGDrive")
    raw_json_after = fake_keyring.get("ATBCmder_VFS:VFS_Passwords_JSON")
    if raw_json_after:
        data_after = json.loads(raw_json_after)
        assert "MyGDrive" not in data_after


def test_cloud_credentials_migration_from_xml(mock_vfs_config, monkeypatch):
    """Verify that legacy XML connections containing plaintext credentials migrate to keyring and sanitize XML."""
    fake_keyring: dict[str, str] = {}
    monkeypatch.setattr("keyring.get_password", lambda service, user: fake_keyring.get(f"{service}:{user}"))
    monkeypatch.setattr("keyring.set_password", lambda service, user, pwd: fake_keyring.update({f"{service}:{user}": pwd}))
    monkeypatch.setattr("keyring.delete_password", lambda service, user: fake_keyring.pop(f"{service}:{user}", None))

    legacy_xml = [
        {
            "label": "LegacyDropbox",
            "scheme": "dropbox",
            "user": "dropboxer@test.com",
            "custom_client_id": "legacy_app_key_999",
            "custom_client_secret": "legacy_app_secret_888",
        }
    ]
    mock_vfs_config.get_connections.return_value = legacy_xml

    mgr = ConnectionManager()
    # Should have migrated to keyring
    cid, sec = mgr.get_client_credentials("LegacyDropbox")
    assert cid == "legacy_app_key_999"
    assert sec == "legacy_app_secret_888"

    # Keyring should have saved it
    raw_json = fake_keyring.get("ATBCmder_VFS:VFS_Passwords_JSON")
    assert raw_json is not None
    data = json.loads(raw_json)
    assert data["LegacyDropbox"]["client_id"] == "legacy_app_key_999"
    assert data["LegacyDropbox"]["client_secret"] == "legacy_app_secret_888"

    # XML must be sanitized via save()
    assert mock_vfs_config.set_connections.called
    saved_list = mock_vfs_config.set_connections.call_args[0][0]
    assert saved_list[0].get("custom_client_id", "") == ""
    assert saved_list[0].get("custom_client_secret", "") == ""


def test_legacy_password_compatibility_in_keyring(mock_vfs_config, monkeypatch):
    """Verify that existing string passwords in VFS_Passwords_JSON continue to work alongside dict entries."""
    initial_store = {
        "OldSFTP": "sftp_secret_pass",
        "NewGDrive": {
            "password": "",
            "client_id": "gdrive_id",
            "client_secret": "gdrive_sec",
        },
    }
    fake_keyring = {"ATBCmder_VFS:VFS_Passwords_JSON": json.dumps(initial_store)}
    monkeypatch.setattr("keyring.get_password", lambda service, user: fake_keyring.get(f"{service}:{user}"))
    monkeypatch.setattr("keyring.set_password", lambda service, user, pwd: fake_keyring.update({f"{service}:{user}": pwd}))
    monkeypatch.setattr("keyring.delete_password", lambda service, user: fake_keyring.pop(f"{service}:{user}", None))

    conn_sftp = {
        "label": "OldSFTP",
        "scheme": "sftp",
        "host": "sftp.test.com",
        "save_password": True,
    }
    conn_gdrive = {
        "label": "NewGDrive",
        "scheme": "gdrive",
        "user": "test@gmail.com",
        "save_password": False,
    }
    mock_vfs_config.get_connections.return_value = [conn_sftp, conn_gdrive]

    mgr = ConnectionManager()
    # SFTP should read string password
    assert mgr.get_password("OldSFTP") == "sftp_secret_pass"
    assert mgr.get_client_credentials("OldSFTP") == ("", "")

    # GDrive should read dict credentials
    assert mgr.get_password("NewGDrive") == ""
    assert mgr.get_client_credentials("NewGDrive") == ("gdrive_id", "gdrive_sec")


def test_connection_manager_load_does_not_access_keyring_without_migration(mock_vfs_config, monkeypatch):
    """Verify that ConnectionManager.load() does NOT touch keyring on app startup if no plaintext migration is needed."""
    keyring_accessed = []
    fake_keyring = {"ATBCmder_VFS:VFS_Passwords_JSON": json.dumps({"MyFTP": "stored_pass"})}

    def _get_pwd(service, user):
        keyring_accessed.append((service, user))
        return fake_keyring.get(f"{service}:{user}")

    monkeypatch.setattr("keyring.get_password", _get_pwd)

    # Normal connections without plaintext client credentials
    saved_data = [
        {
            "label": "MyFTP",
            "scheme": "ftp",
            "host": "ftp.example.com",
            "user": "user",
            "save_password": True,
        },
        {
            "label": "MyGDrive",
            "scheme": "gdrive",
            "user": "user@gmail.com",
            "save_password": False,
        },
    ]
    mock_vfs_config.get_connections.return_value = saved_data

    # Instantiating ConnectionManager (e.g. at app startup to build menus)
    mgr = ConnectionManager()
    assert len(mgr.list_connections()) == 2
    # Crucial assertion: Keyring must NOT have been called during load!
    assert len(keyring_accessed) == 0

    # Only when get_password is explicitly called does keyring get accessed
    pwd = mgr.get_password("MyFTP")
    assert pwd == "stored_pass"
    assert len(keyring_accessed) == 1
    assert keyring_accessed[0] == ("ATBCmder_VFS", "VFS_Passwords_JSON")

    # Subsequent access uses in-memory cache and does not hit keyring again
    pwd2 = mgr.get_password("MyFTP")
    assert pwd2 == "stored_pass"
    assert len(keyring_accessed) == 1


