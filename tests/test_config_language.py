import pytest
import atbcmder.core.config as config_module
from atbcmder.core.config import Config

def test_config_default_language_is_auto(monkeypatch, tmp_path):
    # Test that a fresh config defaults po_file to "auto"
    config_file = tmp_path / "atbcmder.xml"
    monkeypatch.setattr(config_module, "_CONFIG_FILE", config_file)
    config_module.Config._instance = None
    
    cfg = Config()
    
    # Check default
    assert cfg.get("language", "po_file", default=None) == "auto"
