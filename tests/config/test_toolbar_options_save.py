"""
Tests for Issue #62: Fix added toolbar buttons not taking effect due to config overwrite
by middle toolbar options page.
"""

from unittest.mock import MagicMock
import pytest
from PySide6.QtGui import QIcon

from atbcmder.core.config import Config
from atbcmder.core.toolbar_manager import ToolbarDef, ToolbarItem, ToolbarManager
from atbcmder.ui.utils import get_action_icon, generate_fallback_icon
from atbcmder.ui.options.page_toolbar import ToolbarOptionsPage, MiddleToolbarOptionsPage


def test_toolbar_item_children_normalization():
    """Ensure children is always a list even when deserialized from empty string or None."""
    item_empty_str = ToolbarItem(item_type="menu", children="")
    assert isinstance(item_empty_str.children, list)
    assert item_empty_str.children == []

    item_none = ToolbarItem(item_type="menu", children=None)
    assert isinstance(item_none.children, list)
    assert item_none.children == []

    item_with_dict = ToolbarItem(
        item_type="menu",
        children=[{"item_type": "button", "command_id": "cm_Copy", "children": ""}]
    )
    assert isinstance(item_with_dict.children, list)
    assert len(item_with_dict.children) == 1
    assert isinstance(item_with_dict.children[0], ToolbarItem)
    assert isinstance(item_with_dict.children[0].children, list)
    assert item_with_dict.children[0].children == []


def test_toolbar_manager_instance_singleton():
    """Ensure ToolbarManager.instance() provides a shared instance across callers."""
    ToolbarManager.reset_instance()
    mgr1 = ToolbarManager.instance()
    mgr2 = ToolbarManager.instance()
    assert mgr1 is mgr2
    ToolbarManager.reset_instance()


def test_toolbar_manager_save_targeted():
    """Ensure save(toolbar_name) performs a targeted update to config without overwriting others."""
    ToolbarManager.reset_instance()
    cfg = Config()

    # Setup initial config with main and middle
    initial_data = [
        {"name": "main", "visible": True, "items": [{"command_id": "cm_Refresh", "item_type": "button"}]},
        {"name": "middle", "visible": True, "items": [{"command_id": "cm_TargetEqualSource", "item_type": "button"}]}
    ]
    cfg.set("ui", "toolbars", initial_data)

    mgr = ToolbarManager()
    mgr.load()

    # Modify main in manager
    main_tb = mgr.get_toolbar("main")
    assert main_tb is not None
    main_tb.items.append(ToolbarItem(item_type="button", command_id="cm_About"))

    # Targeted save of main only
    mgr.save("main")

    saved_data = cfg.get("ui", "toolbars")
    main_entry = next((t for t in saved_data if t["name"] == "main"), None)
    middle_entry = next((t for t in saved_data if t["name"] == "middle"), None)

    assert main_entry is not None
    assert any(i.get("command_id") == "cm_About" for i in main_entry["items"])
    assert middle_entry is not None
    assert any(i.get("command_id") == "cm_TargetEqualSource" for i in middle_entry["items"])


def test_options_dialog_toolbar_pages_coexist_no_overwrite(qapp):
    """Ensure ToolbarOptionsPage and MiddleToolbarOptionsPage saving in succession do not overwrite each other."""
    ToolbarManager.reset_instance()
    cfg = Config()

    # Ensure baseline toolbars exist
    mgr = ToolbarManager.instance()
    mgr.reset_to_defaults()

    page_main = ToolbarOptionsPage()
    page_middle = MiddleToolbarOptionsPage()

    # Simulate user adding a button on the main toolbar page
    new_btn = ToolbarItem(item_type="button", command_id="cm_About")
    page_main._add_tree_node(page_main.tree, new_btn)

    # Save both pages sequentially as OptionsDialog._save_pages does
    page_main.save_settings()
    page_middle.save_settings()

    # Check that in Config and in ToolbarManager, the added button still exists on main
    toolbars_in_cfg = cfg.get("ui", "toolbars")
    main_in_cfg = next((t for t in toolbars_in_cfg if t["name"] == "main"), None)
    assert main_in_cfg is not None
    cmd_ids_main = [i.get("command_id") for i in main_in_cfg["items"]]
    assert "cm_About" in cmd_ids_main, "Added button cm_About was overwritten by MiddleToolbarOptionsPage!"

    middle_in_cfg = next((t for t in toolbars_in_cfg if t["name"] == "middle"), None)
    assert middle_in_cfg is not None
    cmd_ids_middle = [i.get("command_id") for i in middle_in_cfg["items"]]
    assert "cm_TargetEqualSource" in cmd_ids_middle

    ToolbarManager.reset_instance()


def test_get_action_icon_fallback_for_iconless_command(qapp):
    """Ensure get_action_icon produces a valid, non-null fallback icon for commands without predefined icons."""
    icon = get_action_icon("cm_About")
    assert isinstance(icon, QIcon)
    assert not icon.isNull(), "Expected fallback icon for cm_About but got null QIcon"

    fallback = generate_fallback_icon("cm_About", 38)
    assert isinstance(fallback, QIcon)
    assert not fallback.isNull()


def test_cmd_config_toolbars():
    """Ensure MainWindow.cmd_ConfigToolbars delegates to cmd_Options('Toolbar')."""
    from atbcmder.ui.main_window import MainWindow
    win = MainWindow.__new__(MainWindow)
    win.cmd_Options = MagicMock()

    MainWindow.cmd_ConfigToolbars(win)
    win.cmd_Options.assert_called_once_with("Toolbar")
