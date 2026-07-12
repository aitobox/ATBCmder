import pytest
import atbcmder.core.config as config_mod
from atbcmder.core.config import Config

def test_hotlist_defaults_and_crud(tmp_path):
    cfg_file = tmp_path / "test.xml"
    config_mod._CONFIG_FILE = cfg_file
    config_mod._CONFIG_DIR = tmp_path
    
    Config._instance = None
    cfg = Config()
    
    # Should default to empty list
    items = cfg.get("hotlist", "items", default=[])
    assert items == []
    
    # Check other defaults
    assert cfg.get("hotlist", "add_target") is False
    assert cfg.get("hotlist", "insert_position") == "smart"
    
    # Ensure old bookmarks key is gone
    assert cfg.get("bookmarks", default=None) is None
    
    # Test setting
    new_items = [{"name": "Downloads", "path": "/tmp/dl"}]
    cfg.set("hotlist", "items", new_items)
    cfg.save()
    
    # Reload and check
    Config._instance = None
    cfg2 = Config()
    assert cfg2.get("hotlist", "items") == new_items
