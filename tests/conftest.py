import pytest
from atbcmder.core.config import Config
import atbcmder.core.config as cfg_mod

@pytest.fixture(autouse=True)
def _isolate_config_global(tmp_path, monkeypatch):
    """Isolate config to a temp file so tests don't pollute the real config."""
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None
    yield
    Config._instance = None


@pytest.fixture(autouse=True)
def _mock_qmessagebox(monkeypatch):
    """Prevent QMessageBox from blocking tests."""
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
