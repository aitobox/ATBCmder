import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar
from atbcmder.ui.file_panel import FilePanel
from atbcmder.core.theme_manager import ThemeManager


def test_mac_breadcrumb_bar(qtbot):
    bar = MacBreadcrumbBar("/Users/test/Documents")
    qtbot.addWidget(bar)
    
    assert bar.current_path == "/Users/test/Documents"
    assert bar.segment_count() >= 3
    
    events = []
    bar.path_selected.connect(lambda p: events.append(p))
    
    bar.set_path("/Users/test/Downloads")
    assert bar.current_path == "/Users/test/Downloads"


def test_file_panel_breadcrumb_integration(qtbot):
    panel = FilePanel("/")
    qtbot.addWidget(panel)
    panel.show()

    ThemeManager.instance().apply("classic")
    assert panel.breadcrumb_bar.isHidden()
    assert not panel.path_edit.isHidden()

    ThemeManager.instance().apply("stylish")
    assert not panel.breadcrumb_bar.isHidden()
    assert panel.path_edit.isHidden()
    assert panel.breadcrumb_bar.current_path == "/"

    # Clean up theme
    ThemeManager.instance().apply("classic")


def test_mac_breadcrumb_bar_chevron_menu(qtbot, tmp_path):
    sub1 = tmp_path / "SubDir1"
    sub2 = tmp_path / "SubDir2"
    sub1.mkdir()
    sub2.mkdir()

    bar = MacBreadcrumbBar(str(sub1))
    qtbot.addWidget(bar)
    bar.show()

    # Verify segment count and chevrons
    assert bar.segment_count() >= 2

    # Check dropdown submenu logic
    selected_paths = []
    bar.path_selected.connect(lambda p: selected_paths.append(p))

    # Trigger chevron click for parent dir
    from atbcmder.ui.breadcrumb_bar import ChevronButton, FolderDropdownPopup, FolderPopupManager
    chevron_buttons = bar.findChildren(ChevronButton)
    assert len(chevron_buttons) >= 2

    # Verify popup creation with single-column list widget and direct row clicking
    cb = chevron_buttons[0]
    popup = FolderDropdownPopup(cb.full_path, parent=cb)
    popup.path_selected.connect(lambda p: selected_paths.append(p))
    assert popup.list_widget.count() >= 1
    
    # Simulate clicking item widget
    item = popup.list_widget.item(0)
    row_w = popup.list_widget.itemWidget(item)
    assert row_w is not None

    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QPointF
    ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    row_w.mousePressEvent(ev)
    assert len(selected_paths) == 1
    FolderPopupManager.instance().close_all()
