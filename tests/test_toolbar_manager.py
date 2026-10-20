"""
Tests for the toolbar manager.
"""

import pytest

from atbcmder.core.toolbar_manager import ToolbarItem, ToolbarDef, ToolbarManager


class TestToolbarItem:
    def test_button(self):
        item = ToolbarItem(item_type="button", command_id="cm_Copy")
        assert item.item_type == "button"
        assert item.command_id == "cm_Copy"

    def test_separator(self):
        item = ToolbarItem(item_type="separator")
        assert item.item_type == "separator"
        assert item.command_id is None

    def test_toolbar_item_new_fields(self):
        item = ToolbarItem(item_type="external", command_id="echo", command_args="-v %f", children=[])
        assert item.command_args == "-v %f"
        assert item.children == []


class TestToolbarManager:
    def test_load_defaults(self):
        mgr = ToolbarManager()
        tb = mgr.get_toolbar("main")
        assert tb is not None
        assert len(tb.items) > 0

    def test_toolbar_defaults_expanded(self):
        mgr = ToolbarManager()
        tb = mgr.get_toolbar("main")
        ids = [i.command_id for i in tb.items if i.command_id]
        assert "cm_RunTerm" in ids
        from atbcmder.core.config import Config
        assert ("cm_Options" in ids) is (Config().get("ui", "theme") != "stylish")
        assert "cm_BriefView" in ids

    def test_list_toolbars(self):
        mgr = ToolbarManager()
        tbs = mgr.list_toolbars()
        assert len(tbs) >= 1

    def test_add_toolbar(self):
        mgr = ToolbarManager()
        tb = ToolbarDef(name="test_tb", visible=True, items=[])
        assert mgr.add_toolbar(tb) is True
        assert mgr.get_toolbar("test_tb") is not None
        mgr.delete_toolbar("test_tb")

    def test_add_toolbar_duplicate(self):
        mgr = ToolbarManager()
        tb = ToolbarDef(name="main")
        assert mgr.add_toolbar(tb) is False  # already exists

    def test_add_item(self):
        mgr = ToolbarManager()
        item = ToolbarItem(item_type="button", command_id="cm_NewTab")
        assert mgr.add_item("main", item) is True
        mgr.remove_item("main", len(mgr.get_toolbar("main").items) - 1)

    def test_remove_item(self):
        mgr = ToolbarManager()
        item = ToolbarItem(item_type="separator")
        mgr.add_item("main", item)
        count_before = len(mgr.get_toolbar("main").items)
        assert mgr.remove_item("main", count_before - 1) is True
        assert len(mgr.get_toolbar("main").items) == count_before - 1

    def test_move_item(self):
        mgr = ToolbarManager()
        mgr.add_item("main", ToolbarItem(item_type="separator"))
        mgr.add_item("main", ToolbarItem(item_type="spacer"))
        count = len(mgr.get_toolbar("main").items)
        assert mgr.move_item("main", count - 2, count - 1) is True

    def test_reset_to_defaults(self):
        mgr = ToolbarManager()
        mgr.reset_to_defaults()
        tb = mgr.get_toolbar("main")
        assert tb is not None
        assert any(i.command_id == "cm_Copy" for i in tb.items)

    def test_delete_toolbar(self):
        mgr = ToolbarManager()
        mgr.add_toolbar(ToolbarDef(name="tmp", items=[]))
        assert mgr.delete_toolbar("tmp") is True
        assert mgr.get_toolbar("tmp") is None

    def test_delete_nonexistent(self):
        mgr = ToolbarManager()
        assert mgr.delete_toolbar("nonexistent") is False

    def test_toolbar_middle_defaults(self):
        mgr = ToolbarManager()
        tb = mgr.get_toolbar("middle")
        assert tb is not None
        ids = [i.command_id for i in tb.items if i.command_id]
        assert "cm_Exchange" in ids
        assert "cm_TargetEqualSource" in ids
        item = next(i for i in tb.items if i.command_id == "cm_TargetEqualSource")
        assert item.icon_name == "folder-target-equal"

    def test_default_config_xml_middle_toolbar(self):
        import importlib.resources
        import xml.etree.ElementTree as ET

        ref = importlib.resources.files("atbcmder.resources").joinpath("default_config.xml")
        with importlib.resources.as_file(ref) as path:
            tree = ET.parse(path)
            root = tree.getroot()
            # Find middle toolbar
            middle_tb = None
            for item in root.findall(".//toolbars/Item"):
                name_elem = item.find("name")
                if name_elem is not None and name_elem.attrib.get("Value") == "middle":
                    middle_tb = item
                    break
            assert middle_tb is not None, "middle toolbar not found in default_config.xml"

            cmd_ids = []
            icon_map = {}
            for btn in middle_tb.findall(".//items/Item"):
                cmd_elem = btn.find("command_id")
                if cmd_elem is not None:
                    cid = cmd_elem.attrib.get("Value")
                    cmd_ids.append(cid)
                    icon_elem = btn.find("icon_name")
                    if icon_elem is not None:
                        icon_map[cid] = icon_elem.attrib.get("Value")

            assert "cm_TargetEqualSource" in cmd_ids
            assert icon_map.get("cm_TargetEqualSource") == "folder-target-equal"