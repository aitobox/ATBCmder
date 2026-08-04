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


def test_hotlist_popup_pageup_pagedown(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    items = [{"name": f"Item {i}", "path": f"/path/{i}"} for i in range(30)]
    cfg.set("items", items)

    parent = QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    popup.show()

    assert popup.list_widget.currentRow() == 0

    # Pressing PageDown in search_edit should move selection down in list_widget
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_PageDown)
    assert popup.list_widget.currentRow() > 0

    row_after_pagedown = popup.list_widget.currentRow()

    # Pressing PageUp in search_edit should move selection back up in list_widget
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_PageUp)
    assert popup.list_widget.currentRow() < row_after_pagedown


def test_hotlist_popup_home_end(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    items = [{"name": f"Item {i}", "path": f"/path/{i}"} for i in range(30)]
    cfg.set("items", items)

    parent = QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    popup.show()

    assert popup.list_widget.currentRow() == 0

    # Pressing End in search_edit should jump to last item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_End)
    assert popup.list_widget.currentRow() == 29

    # Pressing Home in search_edit should jump back to first item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Home)
    assert popup.list_widget.currentRow() == 0

    # macOS Cmd+Right / Cmd+Down should jump to last item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Right, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 29

    # macOS Cmd+Left / Cmd+Up should jump to first item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Left, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 0

    # macOS Cmd+Down should jump to last item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Down, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 29

    # macOS Cmd+Up should jump to first item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Up, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 0




