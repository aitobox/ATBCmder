import pytest
import os
import json
from unittest.mock import patch
from atbcmder.vfs.vfs_config import VFSConfig

@pytest.fixture(autouse=True)
def _isolate_vfs_config(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.vfs.vfs_config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.vfs.vfs_config._VFS_CONFIG_FILE", tmp_path / "atbvfs.xml")
    VFSConfig._instance = None
    yield
    VFSConfig._instance = None

def test_vfs_config_crud():
    cfg = VFSConfig()
    cfg.load()
    assert cfg.get_connections() == []
    
    conns = [{"label": "test", "scheme": "sftp", "host": "localhost"}]
    cfg.set_connections(conns)
    cfg.save()
    
    cfg2 = VFSConfig()
    cfg2.load()
    assert len(cfg2.get_connections()) == 1
    assert cfg2.get_connections()[0]["label"] == "test"

@patch("atbcmder.core.config.Config.get")
@patch("atbcmder.core.config.Config.set")
def test_vfs_config_migration(mock_set, mock_get):
    # Mock legacy data
    legacy_data = [{"label": "legacy", "scheme": "ftp", "host": "ftp.old.com"}]
    mock_get.return_value = json.dumps(legacy_data)
    
    cfg = VFSConfig()
    cfg.load()
    
    # Should have migrated
    assert len(cfg.get_connections()) == 1
    assert cfg.get_connections()[0]["label"] == "legacy"
    
    # Should have cleared legacy config
    mock_set.assert_called_once_with("network", "connections", [])


def test_vfs_config_app_version(tmp_path):
    import xml.etree.ElementTree as ET
    from atbcmder.core.version_manager import get_current_version

    cfg = VFSConfig()
    cfg.save()

    vfs_file = tmp_path / "atbvfs.xml"
    assert vfs_file.exists()
    root = ET.parse(vfs_file).getroot()
    assert root.tag == "VFSCONFIG"
    assert root.attrib.get("app_version") == get_current_version()

