import pytest
from atbcmder.core.config import Config
from atbcmder.core.hotlist_config import HotlistConfig


@pytest.fixture(autouse=True)
def temp_config_dir(monkeypatch, tmp_path):
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.hotlist_config.config_directory", lambda: tmp_path)
    Config._instance = None
    HotlistConfig._reset_instance()
    yield tmp_path
    Config._instance = None
    HotlistConfig._reset_instance()


def test_hotlist_defaults_and_crud():
    cfg = HotlistConfig()

    # Check defaults
    assert cfg.get("hotlist", "add_target") is False
    assert cfg.get("hotlist", "insert_position") == "smart"

    # Test setting
    new_items = [{"name": "Downloads", "path": "/tmp/dl"}]
    cfg.set("hotlist", "items", new_items)
    cfg.save()

    # Reload and check
    HotlistConfig._reset_instance()
    cfg2 = HotlistConfig()
    assert cfg2.get("hotlist", "items") == new_items
