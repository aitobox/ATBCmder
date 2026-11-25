import pytest
import atbcmder.core.config as config_module
from atbcmder.core.config import Config

def test_config_default_language_is_auto():
    # Test that a fresh config defaults po_file to "auto"
    cfg = Config()
    
    # Check default
    assert cfg.get("language", "po_file", default=None) == "auto"
