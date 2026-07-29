import pytest
from atbcmder.core.config import Config
import atbcmder.core.config as cfg_mod
import atbcmder.vfs.vfs_config as vfs_cfg_mod
from atbcmder.vfs.vfs_config import VFSConfig

@pytest.fixture(autouse=True)
def _isolate_config_global(tmp_path, monkeypatch):
    """Isolate config and VFSConfig to temp files so tests don't pollute real config."""
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None
    
    monkeypatch.setattr(vfs_cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(vfs_cfg_mod, "_VFS_CONFIG_FILE", tmp_path / "test_atbvfs.xml")
    VFSConfig._instance = None
    
    yield
    Config._instance = None
    VFSConfig._instance = None

@pytest.fixture(autouse=True)
def _mock_qmessagebox(monkeypatch):
    """Prevent QMessageBox from blocking tests."""
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
