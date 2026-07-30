import pytest
from PySide6.QtWidgets import QWidget
from atbcmder.ui.hotlist_popup import HotlistPopup
from atbcmder.core.hotlist_config import HotlistConfig

def test_hotlist_popup_filtering(qtbot, tmp_path):
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    cfg.set("items", [
        {"name": "Downloads", "path": "/Users/foo/Downloads"},
        {"name": "Docs", "path": "/Users/foo/Documents"}
    ])
    
    parent = QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    
    assert popup.list_widget.count() == 2
    
    # Filter by name
    popup.search_edit.setText("down")
    assert popup.list_widget.item(0).isHidden() is False
    assert popup.list_widget.item(1).isHidden() is True
    
    # Filter by path
    popup.search_edit.setText("doc")
    assert popup.list_widget.item(0).isHidden() is True
    assert popup.list_widget.item(1).isHidden() is False

def test_hotlist_popup_default_config(qtbot):
    HotlistConfig._reset_instance()
    parent = QWidget()
    popup = HotlistPopup(current_path="/current/path", parent=parent)
    qtbot.addWidget(popup)
    assert isinstance(popup._cfg, HotlistConfig)

