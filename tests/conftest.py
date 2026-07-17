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
