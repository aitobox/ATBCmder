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

