"""Tests for upgrade configuration defaults."""
from atbcmder.core.config import _DEFAULTS


def test_upgrade_config_defaults():
    assert "upgrade" in _DEFAULTS
    assert _DEFAULTS["upgrade"]["check_url"] == "https://storage.aitobox.com/@s/bNAshV6G/ATBCmder"
    assert _DEFAULTS["upgrade"]["download_dir"] == ""
    assert _DEFAULTS["upgrade"]["auto_check_on_startup"] is False
