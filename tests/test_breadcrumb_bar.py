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

    # Breadcrumb bar is now active and visible across all themes
    for theme in ["classic", "stylish", "dark", "light"]:
        ThemeManager.instance().apply(theme)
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
    from atbcmder.ui.breadcrumb_bar import ChevronButton, BreadcrumbFolderMenu
    chevron_buttons = bar.findChildren(ChevronButton)
    assert len(chevron_buttons) >= 2

    # Verify menu population with system icons in single scrollable column
    cb = chevron_buttons[0]
    menu = cb.menu()
    assert isinstance(menu, BreadcrumbFolderMenu)
    menu._populate()
    assert len(menu._columns) >= 1
    col0 = menu._columns[0][0]
    assert col0.count() >= 1
    item = col0.item(0)
    assert not item.icon().isNull()

    # Simulate item click
    menu._on_item_clicked(item)
    assert len(selected_paths) == 1
