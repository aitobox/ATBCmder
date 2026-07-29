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
    assert mock_vfs_config.save.called

