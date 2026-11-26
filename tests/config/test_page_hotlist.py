# atbcmder/tests/test_page_hotlist.py
import pytest
from PySide6.QtWidgets import QWidget
from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
from atbcmder.core.hotlist_config import HotlistConfig

def test_page_hotlist_crud(qtbot, tmp_path):
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    cfg.set("items", [
        {"name": "Downloads", "path": "/dl"}
    ])
    
    page = DirectoryHotlistPage()
    qtbot.addWidget(page)
    
    # Initial load
    assert page.list_widget.count() == 1
    
    # Add new item
    page.btn_add.click()
    assert page.list_widget.count() == 2
    
    # Select new item and edit
    page.list_widget.setCurrentRow(1)
    page.edit_name.setText("NewName")
    page.edit_path.setText("/new/path")
    
    # Save settings
    page.save_settings()
    
    # Verify config
    items = cfg.get("items")
    assert len(items) == 2
    assert items[1]["name"] == "NewName"
    assert items[1]["path"] == "/new/path"


def test_page_hotlist_hides_other_options_and_preserves_xml_roundtrip(qtbot, tmp_path):
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    cfg.set("hotlist", "add_target", True)
    cfg.set("hotlist", "full_expand", True)
    cfg.set("hotlist", "show_path_in_popup", True)
    cfg.set("hotlist", "show_only_valid_env", False)
    cfg.set("hotlist", "insert_position", "bottom")
    cfg.set("hotlist", "filename_style", "relative")
    cfg.set("hotlist", "path_relative_to", "/custom/base")

    page = DirectoryHotlistPage()
    qtbot.addWidget(page)

    assert page._group.isHidden() is True
    assert not page._group.isEnabled()
    assert not page.editor_group.isHidden()
    assert page.list_widget.isEnabled()

    page.save_settings()

    HotlistConfig._reset_instance()
    reloaded = HotlistConfig()
    reloaded._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    reloaded._load()
    assert reloaded.get("hotlist", "add_target") is True
    assert reloaded.get("hotlist", "full_expand") is True
    assert reloaded.get("hotlist", "show_path_in_popup") is True
    assert reloaded.get("hotlist", "show_only_valid_env") is False
    assert reloaded.get("hotlist", "insert_position") == "bottom"
    assert reloaded.get("hotlist", "filename_style") == "relative"
    assert reloaded.get("hotlist", "path_relative_to") == "/custom/base"

