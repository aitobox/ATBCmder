"""
Tests for HotlistConfig singleton and atbhotlist.xml management.
"""
import os
import shutil
import tempfile
from pathlib import Path
import pytest

from atbcmder.core.config import Config, config_directory
from atbcmder.core.hotlist_config import HotlistConfig


@pytest.fixture(autouse=True)
def temp_config_dir(monkeypatch, tmp_path):
    """Use a temporary directory for config tests."""
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.hotlist_config.config_directory", lambda: tmp_path)
    
    # Reset singletons
    Config._instance = None
    HotlistConfig._reset_instance()
    
    yield tmp_path
    
    Config._instance = None
    HotlistConfig._reset_instance()


def test_singleton_behavior():
    cfg1 = HotlistConfig()
    cfg2 = HotlistConfig()
    assert cfg1 is cfg2

    HotlistConfig._reset_instance()
    cfg3 = HotlistConfig()
    assert cfg3 is not cfg1


def test_default_values():
    cfg = HotlistConfig()
    # Test positional default arguments (mimicking Config.get behavior)
    assert cfg.get("hotlist", "add_target", False) is False
    assert cfg.get("add_target", False) is False
    assert cfg.get("hotlist", "full_expand", False) is False
    assert cfg.get("hotlist", "show_path_in_popup", False) is False
    assert cfg.get("hotlist", "show_only_valid_env", True) is True
    assert cfg.get("hotlist", "insert_position", "") == "smart"
    assert cfg.get("hotlist", "filename_style", "") == "absolute"
    assert cfg.get("hotlist", "path_relative_to", "") == "%COMMANDER_PATH%"
    assert isinstance(cfg.get("hotlist", "items", []), list)

    # Test positional default fallback for non-existent key
    assert cfg.get("hotlist", "non_existent_key", "pos_fallback") == "pos_fallback"
    assert cfg.get("non_existent_key", "pos_fallback") == "pos_fallback"

    # Test keyword default arguments
    assert cfg.get("hotlist", "add_target", default=False) is False
    assert cfg.get("add_target", default=False) is False
    assert cfg.get("hotlist", "non_existent_key", default="kw_fallback") == "kw_fallback"


def test_get_and_set():
    cfg = HotlistConfig()
    
    # Test setting with 'hotlist' prefix
    cfg.set("hotlist", "add_target", True)
    assert cfg.get("hotlist", "add_target") is True
    assert cfg.get("add_target") is True
    assert cfg.get("hotlist", "add_target", False) is True
    assert cfg.get("add_target", False) is True

    # Test setting without 'hotlist' prefix
    cfg.set("full_expand", True)
    assert cfg.get("hotlist", "full_expand") is True
    assert cfg.get("full_expand") is True
    assert cfg.get("hotlist", "full_expand", False) is True
    assert cfg.get("full_expand", False) is True

    # Test default value fallback for non-existent key
    assert cfg.get("hotlist", "non_existent_key", "fallback") == "fallback"
    assert cfg.get("non_existent_key", "fallback") == "fallback"
    assert cfg.get("hotlist", "non_existent_key", default="fallback") == "fallback"
    assert cfg.get("non_existent_key", default="fallback") == "fallback"

    # Test get all hotlist dict
    full_dict = cfg.get("hotlist")
    assert isinstance(full_dict, dict)
    assert full_dict.get("add_target") is True


def test_save_and_load(temp_config_dir):
    cfg = HotlistConfig()
    new_items = [
        {"name": "Home", "path": "/Users/testuser"},
        {"name": "Docs", "path": "/Users/testuser/Documents"},
    ]
    cfg.set("hotlist", "items", new_items)
    cfg.set("hotlist", "add_target", True)
    cfg.save()

    target_file = temp_config_dir / "atbhotlist.xml"
    assert target_file.exists()

    # Reset instance and reload
    HotlistConfig._reset_instance()
    reloaded_cfg = HotlistConfig()
    assert reloaded_cfg.get("hotlist", "add_target") is True
    loaded_items = reloaded_cfg.get("hotlist", "items")
    assert len(loaded_items) == 2
    assert loaded_items[0]["name"] == "Home"
    assert loaded_items[0]["path"] == "/Users/testuser"


def test_legacy_bookmarks_migration(temp_config_dir):
    # Setup legacy bookmarks in Config singleton before HotlistConfig initialization
    main_cfg = Config()
    legacy_bookmarks = ["/Users/test/folder1", "/Users/test/folder2"]
    main_cfg.set("bookmarks", legacy_bookmarks)
    main_cfg.save()

    # Make sure atbhotlist.xml does NOT exist
    hotlist_file = temp_config_dir / "atbhotlist.xml"
    if hotlist_file.exists():
        hotlist_file.unlink()

    # Initializing HotlistConfig should trigger migration
    hotlist_cfg = HotlistConfig()
    items = hotlist_cfg.get("hotlist", "items")
    assert len(items) >= 2
    paths = [item["path"] for item in items]
    assert "/Users/test/folder1" in paths
    assert "/Users/test/folder2" in paths

    # Verify atbhotlist.xml was created and saved
    assert hotlist_file.exists()


def test_legacy_config_hotlist_migration(temp_config_dir):
    # Setup legacy hotlist dict in Config singleton
    main_cfg = Config()
    legacy_hotlist = {
        "items": [{"name": "LegacyDir", "path": "/var/legacy"}],
        "add_target": True,
        "full_expand": True,
    }
    main_cfg.set("hotlist", legacy_hotlist)
    main_cfg.save()

    hotlist_file = temp_config_dir / "atbhotlist.xml"
    if hotlist_file.exists():
        hotlist_file.unlink()

    hotlist_cfg = HotlistConfig()
    assert hotlist_cfg.get("hotlist", "add_target") is True
    assert hotlist_cfg.get("hotlist", "full_expand") is True
    items = hotlist_cfg.get("hotlist", "items")
    assert any(i["name"] == "LegacyDir" for i in items)


def test_defaults_dict_no_hotlist():
    from atbcmder.core.config import _DEFAULTS
    assert "hotlist" not in _DEFAULTS


def test_main_initialize_hotlist_config_migration(temp_config_dir):
    from atbcmder.main import _initialize_hotlist_config
    main_cfg = Config()
    legacy_hotlist = {
        "items": [{"name": "LegacyDir", "path": "/var/legacy"}],
        "add_target": True,
    }
    main_cfg.set("hotlist", legacy_hotlist)
    main_cfg.save()

    hotlist_file = temp_config_dir / "atbhotlist.xml"
    if hotlist_file.exists():
        hotlist_file.unlink()

    _initialize_hotlist_config()

    assert hotlist_file.exists()
    hotlist_cfg = HotlistConfig()
    assert hotlist_cfg.get("hotlist", "add_target") is True
    items = hotlist_cfg.get("hotlist", "items")
    assert any(i["name"] == "LegacyDir" for i in items)
    assert main_cfg.get("hotlist") is None


def test_main_initialize_hotlist_config_new_install(temp_config_dir):
    from atbcmder.main import _initialize_hotlist_config
    hotlist_file = temp_config_dir / "atbhotlist.xml"
    if hotlist_file.exists():
        hotlist_file.unlink()

    _initialize_hotlist_config()

    assert hotlist_file.exists()
    hotlist_cfg = HotlistConfig()
    items = hotlist_cfg.get("hotlist", "items")
    assert len(items) > 0

