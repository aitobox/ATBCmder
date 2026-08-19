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
    menu = cb._menu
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


def test_breadcrumb_menu_cascade_alignment(qtbot, tmp_path):
    """Test that cascading submenu aligns vertically with the highlighted item."""
    from atbcmder.ui.breadcrumb_bar import BreadcrumbFolderMenu

    root = tmp_path / "MenuRoot"
    root.mkdir()
    d1 = root / "Folder1"
    d2 = root / "Folder2"
    d3 = root / "Folder3"
    d1.mkdir()
    d2.mkdir()
    d3.mkdir()

    # Sub-items in Folder2
    d2_sub1 = d2 / "Child1"
    d2_sub2 = d2 / "Child2"
    d2_sub1.mkdir()
    d2_sub2.mkdir()

    # Sub-item in Child1 (level 3)
    d2_sub1_grand = d2_sub1 / "GrandChild"
    d2_sub1_grand.mkdir()

    menu = BreadcrumbFolderMenu(str(root))
    qtbot.addWidget(menu)
    menu.show()
    qtbot.waitExposed(menu)

    assert len(menu._columns) == 1
    col0, path0, wrapper0, offset0 = menu._columns[0]
    assert offset0 == 0
    assert col0.count() == 3

    # Hover Folder2 in Level 1
    item2 = None
    for i in range(col0.count()):
        if col0.item(i).text() == "Folder2":
            item2 = col0.item(i)
            break
    assert item2 is not None

    menu._on_item_entered(item2, 0)
    assert len(menu._columns) == 2
    col1, path1, wrapper1, offset1 = menu._columns[1]
    assert path1 == str(d2)
    # The top offset of level 2 should be aligned with item2
    assert offset1 >= 0
    # Level 1 highlighted item is now item2
    assert col0.currentItem() == item2

    # Hover Child1 in Level 2
    item_child1 = None
    for i in range(col1.count()):
        if col1.item(i).text() == "Child1":
            item_child1 = col1.item(i)
            break
    assert item_child1 is not None

    menu._on_item_entered(item_child1, 1)
    assert len(menu._columns) == 3
    col2, path2, wrapper2, offset2 = menu._columns[2]
    assert path2 == str(d2_sub1)
    # Level 3 offset aligns with Child1 in col1
    child1_rect = col1.visualItemRect(item_child1)
    child1_top = col1.viewport().mapTo(col1, child1_rect.topLeft()).y() if child1_rect.isValid() else 0
    assert offset2 == max(0, offset1 + child1_top - 2)

    # Hover Folder1 in Level 1 (has no sub-items)
    item1 = None
    for i in range(col0.count()):
        if col0.item(i).text() == "Folder1":
            item1 = col0.item(i)
            break
    assert item1 is not None

    menu._on_item_entered(item1, 0)
    # Should close level 2 and level 3
    assert len(menu._columns) == 1
    assert col0.currentItem() == item1

