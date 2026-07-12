import os
import pytest
import xml.etree.ElementTree as ET
from atbcmder.core.config import Config, xml_to_dict, _LIST_TAGS

@pytest.fixture(autouse=True)
def mock_config_path(tmp_path):
    import atbcmder.core.config as config_mod
    orig_file = config_mod._CONFIG_FILE
    orig_dir = config_mod._CONFIG_DIR
    config_mod._CONFIG_FILE = tmp_path / "doublecmd.xml"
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
    assert cfg.get("toolbar", "icon_size") == 24
    
    # Update with dictionary merge
    cfg.update({
        "toolbar": {
            "icon_size": 32,
            "flat_buttons": False
        },
        "new_section": {
            "some_key": "some_value"
        }
    })
    
    # Verify values are correctly merged
    assert cfg.get("toolbar", "icon_size") == 32
    assert cfg.get("toolbar", "flat_buttons") is False
    assert cfg.get("toolbar", "show_captions") is False  # Original default remains
    assert cfg.get("new_section", "some_key") == "some_value"


def test_list_tags_discovery():
    assert "columns_left" in _LIST_TAGS
    assert "columns_right" in _LIST_TAGS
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
    xml_str = '<columns_left/>'
    elem = ET.fromstring(xml_str)
    res = xml_to_dict(elem)
    assert res == []
    assert isinstance(res, list)


def test_new_hotkey_defaults():
    from atbcmder.core.config import _DEFAULTS
    hotkeys = _DEFAULTS["hotkeys"]
    assert hotkeys["Main"]["Ctrl+PgDn"] == "cm_OpenArchive"
    assert "Editor" in hotkeys
    assert hotkeys["Editor"]["F2"] == "cm_FileSave"
    assert "Differ" in hotkeys
    assert "FindFiles" in hotkeys
    assert "MultiRename" in hotkeys

