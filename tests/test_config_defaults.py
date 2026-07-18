from atbcmder.core.config import _DEFAULTS

def test_default_theme():
    assert _DEFAULTS["ui"]["theme"] == "classic"
