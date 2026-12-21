import os
import pytest
import xml.etree.ElementTree as ET
from atbcmder.core.config import Config, resolve_config_directory, xml_to_dict, _LIST_TAGS

@pytest.fixture(autouse=True)
def mock_config_path(tmp_path):
    import atbcmder.core.config as config_mod
    orig_file = config_mod._CONFIG_FILE
    orig_dir = config_mod._CONFIG_DIR
    config_mod._CONFIG_FILE = tmp_path / "atbcmder.xml"
    config_mod._CONFIG_DIR = tmp_path
    
    # Reset singleton
    config_mod.Config._instance = None
    
    yield
    
    config_mod._CONFIG_FILE = orig_file
    config_mod._CONFIG_DIR = orig_dir
    config_mod.Config._instance = None

def test_xml_config_get_set(tmp_path):
    import atbcmder.core.config as config_mod
    cfg_file = config_mod._CONFIG_FILE
    
    cfg = Config()
    
    # Test setting values
    cfg.set("window", "width", 1000)
    cfg.set("panels", "left_tabs", ["tab1", "tab2"])
    cfg.set("panels", "active_panel", "left")
    cfg.set("custom_section", "single_key", "value")
    
    # Save the config
    cfg.save()
    assert os.path.exists(cfg_file)
    
    # Reset singleton to force reload from the newly saved file
    Config._instance = None
    cfg2 = Config()
    
    # Verify values are correctly read back
    assert cfg2.get("window", "width") == 1000
    assert cfg2.get("panels", "left_tabs") == ["tab1", "tab2"]
    assert cfg2.get("panels", "active_panel") == "left"
    assert cfg2.get("custom_section", "single_key") == "value"
    # Ensure custom_section was loaded as a dict, not a list
    assert isinstance(cfg2.get("custom_section"), dict)

def test_config_update() -> None:
    """Test dictionary merge logic for config using update method."""
    Config._instance = None
    cfg = Config()
    
    # Check default before update
    assert cfg.get("toolbar", "icon_size") == 28
    
    # Update with dictionary merge
    cfg.update({
        "toolbar": {
            "icon_size": 48,
            "flat_buttons": False
        },
        "new_section": {
            "some_key": "some_value"
        }
    })
    
    # Verify values are correctly merged
    assert cfg.get("toolbar", "icon_size") == 48
    assert cfg.get("toolbar", "flat_buttons") is False
    assert cfg.get("toolbar", "show_captions") is False  # Original default remains
    assert cfg.get("new_section", "some_key") == "some_value"


def test_list_tags_discovery():
    assert "panel_column_order" in _LIST_TAGS
    assert "panel_column_visible" not in _LIST_TAGS
    assert "left_tabs" in _LIST_TAGS
    assert "right_tabs" in _LIST_TAGS


def test_xml_to_dict_heuristics():
    # 1. Single-key dictionary XML should be parsed back as a dictionary, not a list
    xml_str = '<custom_section><single_key Value="value" /></custom_section>'
    elem = ET.fromstring(xml_str)
    res = xml_to_dict(elem)
    assert res == {"single_key": "value"}
    assert isinstance(res, dict)

    # 2. List of Items without Key attributes should be parsed as a list
    xml_str = '<my_list><Item Value="val1"/><Item Value="val2"/></my_list>'
    elem = ET.fromstring(xml_str)
    res = xml_to_dict(elem)
    assert res == ["val1", "val2"]
    assert isinstance(res, list)

    # 3. Dict serialized as Item with Key attributes should be parsed as a dict
    xml_str = '<my_dict><Item Key="k1" Value="v1"/><Item Key="k2" Value="v2"/></my_dict>'
    elem = ET.fromstring(xml_str)
    res = xml_to_dict(elem)
    assert res == {"k1": "v1", "k2": "v2"}
    assert isinstance(res, dict)

    # 4. Known list tags should be parsed as empty lists if they have no children
    xml_str = '<panel_column_order/>'
    elem = ET.fromstring(xml_str)
    res = xml_to_dict(elem)
    assert res == []
    assert isinstance(res, list)


def test_new_hotkey_defaults():
    from atbcmder.core.config import _DEFAULTS
    assert "hotkeys" not in _DEFAULTS


def test_semantic_history_default_limit() -> None:
    assert Config().get("semantic_filter", "history_limit") == 1000
    assert Config().get("ui", "cmdline_visible") is False


def test_config_directory_accepts_atbcmder_environment_variable(tmp_path) -> None:
    environment = {"ATBCMDER_CONFIG_PATH": str(tmp_path / "preferences")}

    path = resolve_config_directory(environment)

    assert path == tmp_path / "preferences"
    assert environment["ATBCMDER_CONFIG_PATH"] == str(path)
    assert environment["ATMCMDER_CONFIG_PATH"] == str(path)


# ---------------------------------------------------------------------------
# Export / Import
# ---------------------------------------------------------------------------


def test_export_to_writes_xml_with_metadata(tmp_path):
    cfg = Config()
    cfg.set("window", "width", 1234)
    export_path = tmp_path / "backup.xml"
    cfg.export_to(export_path)
    assert export_path.exists()
    text = export_path.read_text(encoding="utf-8")
    # Metadata comment is present and identifies the app/version/date.
    assert "<!--" in text and "ATBCmder" in text and "exported" in text
    # The config data itself is intact.
    root = ET.parse(export_path).getroot()
    from atbcmder.core.config import xml_to_dict
    data = xml_to_dict(root)
    assert data["window"]["width"] == 1234


def test_export_does_not_modify_active_config(tmp_path):
    cfg = Config()
    original_width = cfg.get("window", "width")
    export_path = tmp_path / "backup.xml"
    cfg.set("window", "width", 4321)
    cfg.export_to(export_path)
    # The in-memory config still has the value we just set; the live
    # config file on disk is unchanged by export_to.
    assert cfg.get("window", "width") == 4321
    import atbcmder.core.config as config_mod
    assert not config_mod._CONFIG_FILE.exists()


def test_import_from_replaces_config(tmp_path):
    cfg = Config()
    cfg.set("window", "width", 100)
    cfg.set("ui", "theme", "classic")
    export_path = tmp_path / "backup.xml"
    cfg.export_to(export_path)

    # Now change values and import the backup to restore them.
    Config._instance = None
    cfg2 = Config()
    cfg2.set("window", "width", 999)
    cfg2.set("ui", "theme", "stylish")
    assert cfg2.get("window", "width") == 999
    cfg2.import_from(export_path)
    assert cfg2.get("window", "width") == 100
    assert cfg2.get("ui", "theme") == "classic"


def test_import_persists_to_disk(tmp_path):
    cfg = Config()
    cfg.set("window", "width", 7777)
    export_path = tmp_path / "backup.xml"
    cfg.export_to(export_path)

    Config._instance = None
    cfg2 = Config()
    cfg2.import_from(export_path)
    assert cfg2.get("window", "width") == 7777

    # Reload from disk to confirm import_from saved.
    import atbcmder.core.config as config_mod
    Config._instance = None
    cfg3 = Config()
    assert cfg3.get("window", "width") == 7777


def test_import_missing_file_raises(tmp_path):
    cfg = Config()
    with pytest.raises(FileNotFoundError):
        cfg.import_from(tmp_path / "does_not_exist.xml")


def test_import_invalid_file_raises(tmp_path):
    bad = tmp_path / "bad.xml"
    bad.write_text("<CONFIG>not a dict value</CONFIG>", encoding="utf-8")
    cfg = Config()
    with pytest.raises(ValueError):
        cfg.import_from(bad)


def test_export_import_roundtrip_preserves_lists(tmp_path):
    cfg = Config()
    cfg.set("panels", "left_tabs", ["a", "b", "c"])
    cfg.set("view", "panel_column_order", ["size", "ext", "owner"])
    export_path = tmp_path / "backup.xml"
    cfg.export_to(export_path)

    Config._instance = None
    cfg2 = Config()
    cfg2.import_from(export_path)
    assert cfg2.get("panels", "left_tabs") == ["a", "b", "c"]
    assert cfg2.get("view", "panel_column_order") == ["size", "ext", "owner"]

def test_auto_refresh_defaults():
    from atbcmder.core.config import Config
    cfg = Config()
    assert cfg.get("auto_refresh", "watch_file_name_change") is True
    assert cfg.get("auto_refresh", "watch_attributes_change") is True
    assert cfg.get("auto_refresh", "watch_only_foreground") is False
    assert cfg.get("auto_refresh", "watch_exclude_dirs") is False
    assert cfg.get("auto_refresh", "exclude_dirs_list") == ""
    assert cfg.get("auto_refresh", "attr_poll_interval") == 30
    assert cfg.get("view", "color_tag_sync_interval_ms") == 30000


def test_write_xml_public(tmp_path):
    target = tmp_path / "test.xml"
    Config.write_xml(target, {"key": "value"}, with_meta=False)
    assert target.exists()
    assert "<key Value=\"value\"" in target.read_text(encoding="utf-8")


def test_config_versioning_load(tmp_path, monkeypatch):
    # Create an old config XML
    config_file = tmp_path / "atbcmder.xml"
    config_file.write_text('<CONFIG app_version="1.0.0"><Item Key="window"><width Value="100"/></Item></CONFIG>')
    
    import atbcmder.core.config as config_mod
    monkeypatch.setattr(config_mod, "_CONFIG_FILE", config_file)
    monkeypatch.setattr(config_mod, "_CONFIG_DIR", tmp_path)
    
    # Mock current version to 2.0.0
    monkeypatch.setattr(config_mod, "get_current_version", lambda: "2.0.0")
    
    # Mock a migration
    import atbcmder.core.config_migrations as migrations
    def dummy_migration(data):
        data["migrated"] = True
        return data
    monkeypatch.setattr(migrations, "_MIGRATION_REGISTRY", {(2, 0, 0): dummy_migration})
    
    config = Config()
    # Ensure instance is recreated for tests
    config._instance = None
    config = Config()
    
    assert config.get("migrated") is True
    # Verify save was triggered, writing the new version
    tree = ET.parse(config_file)
    assert tree.getroot().attrib.get("app_version") == "2.0.0"


def test_hotlist_config_app_version(tmp_path, monkeypatch):
    from atbcmder.core.hotlist_config import HotlistConfig
    from atbcmder.core.version_manager import get_current_version

    hotlist_file = tmp_path / "atbhotlist.xml"
    HotlistConfig._instance = None
    cfg = HotlistConfig()
    monkeypatch.setattr(cfg, "_get_file_path", lambda: hotlist_file)

    cfg.save()
    assert hotlist_file.exists()
    root = ET.parse(hotlist_file).getroot()
    assert root.attrib.get("app_version") == get_current_version()


def test_favtab_config_app_version(tmp_path, monkeypatch):
    from atbcmder.core.fav_tab_config import FavTabConfig
    from atbcmder.core.version_manager import get_current_version

    favtab_file = tmp_path / "atbfavtab.xml"
    FavTabConfig._instance = None
    cfg = FavTabConfig()
    monkeypatch.setattr(cfg, "_get_file_path", lambda: favtab_file)

    cfg.save()
    assert favtab_file.exists()
    root = ET.parse(favtab_file).getroot()
    assert root.attrib.get("app_version") == get_current_version()


def test_config_get_positional_and_keyword_defaults():
    cfg = Config()
    cfg._data["System/LastVersion"] = "1.5.0"
    cfg._data["custom_str"] = "hello"

    # Single-key with keyword default
    assert cfg.get("System/LastVersion", default="") == "1.5.0"
    assert cfg.get("custom_str", default="") == "hello"
    assert cfg.get("non_existent_key", default="fallback") == "fallback"

    # Single-key with positional default
    assert cfg.get("System/LastVersion", "") == "1.5.0"
    assert cfg.get("custom_str", "default_val") == "hello"
    assert cfg.get("non_existent_key", "fallback") == "fallback"
    assert cfg.get("non_existent_key", "") == ""

    # Nested keys
    assert cfg.get("window", "width", default=100) == cfg._data["window"]["width"]
    assert cfg.get("window", "non_existent", default=999) == 999


