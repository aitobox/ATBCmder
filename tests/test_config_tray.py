from atbcmder.core.config import Config


def test_config_minimize_to_tray_default():
    cfg = Config()
    assert cfg.get("ui", "minimize_to_tray", default=False) is False


def test_config_minimize_to_tray_set():
    cfg = Config()
    cfg.set("ui", "minimize_to_tray", True)
    assert cfg.get("ui", "minimize_to_tray") is True
    cfg.set("ui", "minimize_to_tray", False)
