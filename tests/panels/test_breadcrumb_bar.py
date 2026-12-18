import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar
from atbcmder.ui.file_panel import FilePanel
from atbcmder.core.theme_manager import ThemeManager


@pytest.fixture(autouse=True)
def _scan_folders_synchronously(monkeypatch):
    """Give the folder menu's off-thread scan time to finish before it shows "Loading…".

    The 150 ms grace keeps a stalled network mount from freezing the popup; on a busy
    runner a plain local scan can miss it, which leaves these tests reading the placeholder.
    The async path itself is covered in tests/core/test_ui_thread_blocking.py.
    """
    import atbcmder.ui.breadcrumb_bar as bb

    monkeypatch.setattr(bb, "_SCAN_GRACE_MS", 5000)


@pytest.mark.parametrize("theme", ["stylish", "classic"])
def test_collapsed_path_retranslation_keeps_current_button(qtbot, theme):
    """The owning path bar refreshes its existing collapsed-button descriptions."""
    from atbcmder.core import i18n
    from atbcmder.ui.breadcrumb_bar import EllipsisButton

    i18n.change_language("en")
    ThemeManager.instance().apply(theme)
    bar = MacBreadcrumbBar("/a/b/c/d/e/f/g/h")
    qtbot.addWidget(bar)
    bar.resize(250, 32)
    bar._update_layout_for_width(250)
    button = bar.findChildren(EllipsisButton)[0]
    paths = list(button.collapsed_segments)
    assert button.toolTip() == "Show hidden path segments"
    for language, expected in (("zh_CN", "显示隐藏的路径段"),
                               ("fr", "Afficher les segments de chemin masqués"),
                               ("en", "Show hidden path segments")):
        i18n.change_language(language)
        bar.retranslate_ui()
        assert bar.findChildren(EllipsisButton) == [button]
        assert button.toolTip() == expected
        assert button.accessibleName() == expected
        assert button.collapsed_segments == paths


def test_language_switch_refreshes_collapsed_path_in_main_window(qapp, qtbot, monkeypatch, tmp_path):
    """The real application language callback reaches an already collapsed path."""
    from atbcmder.core import i18n
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.ui.breadcrumb_bar import EllipsisButton
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "session.xml")
    i18n.change_language("en")
    win = MainWindow()
    qtbot.addWidget(win)
    bar = win.left_panel.breadcrumb_bar
    bar.set_path("/a/b/c/d/e/f/g/h")
    bar._update_layout_for_width(250)
    button = bar.findChildren(EllipsisButton)[0]
    paths = list(button.collapsed_segments)
    i18n.change_language("zh_CN")
    assert button.toolTip() == "显示隐藏的路径段"
    assert button.accessibleName() == "显示隐藏的路径段"
    assert button.collapsed_segments == paths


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


def test_breadcrumb_minimum_size_hint(qtbot):
    """Verify minimumSizeHint remains compact even with 10+ levels of deep path."""
    deep_path = "/private/var/folders/j2/h7kjxd5937jf7bbm5mqpmph40000gn/T/pytest-of-brainzhang/pytest-551/test_history_command_replays_s0"
    bar = MacBreadcrumbBar(deep_path)
    qtbot.addWidget(bar)
    assert bar.minimumSizeHint().width() <= 80
    assert bar.minimumSizeHint().height() <= max(32, bar.fontMetrics().height() + 16)


def test_breadcrumb_deep_path_collapse(qtbot):
    """Verify intermediate segments collapse into ellipsis button when space is constrained."""
    from atbcmder.ui.breadcrumb_bar import EllipsisButton, SegmentButton

    deep_path = "/private/var/folders/j2/h7kjxd5937jf7bbm5mqpmph40000gn/T/pytest-of-brainzhang/pytest-551/test_history_command_replays_s0"
    bar = MacBreadcrumbBar(deep_path)
    qtbot.addWidget(bar)
    bar.resize(400, 28)
    bar._update_layout_for_width(400)

    # Ellipsis button must be present
    ell_buttons = bar.findChildren(EllipsisButton)
    assert len(ell_buttons) == 1
    ell = ell_buttons[0]
    assert len(ell.collapsed_segments) > 0

    # Intermediate ancestor folders should be collapsed in hierarchical order
    collapsed_names = [name for _, name in ell.collapsed_segments]
    assert "private" in collapsed_names
    assert "folders" in collapsed_names

    # Root segment and tail segment must remain visible
    seg_buttons = bar.findChildren(SegmentButton)
    assert len(seg_buttons) >= 2
    assert seg_buttons[0].text() == "/"
    assert "test_history_command_replays_s0" in seg_buttons[-1].full_path


def test_breadcrumb_ellipsis_menu_selection(qtbot):
    """Verify selecting an item from the ellipsis menu emits path_selected."""
    from atbcmder.ui.breadcrumb_bar import EllipsisButton

    deep_path = "/a/b/c/d/e/f/g/h"
    bar = MacBreadcrumbBar(deep_path)
    qtbot.addWidget(bar)
    bar.resize(250, 28)
    bar._update_layout_for_width(250)

    ell_buttons = bar.findChildren(EllipsisButton)
    assert len(ell_buttons) == 1
    ell = ell_buttons[0]

    selected = []
    ell.path_selected.connect(lambda p: selected.append(p))

    # Trigger action manually simulating menu selection
    assert len(ell.collapsed_segments) >= 1
    target_path, _ = ell.collapsed_segments[0]
    ell.path_selected.emit(target_path)
    assert len(selected) == 1
    assert selected[0] == target_path


def test_breadcrumb_extreme_narrow_elision(qtbot):
    """Verify tail segment button elides text when width is extremely narrow."""
    from atbcmder.ui.breadcrumb_bar import SegmentButton

    deep_path = "/private/var/folders/j2/h7kjxd5937jf7bbm5mqpmph40000gn/T/pytest-of-brainzhang/pytest-551/test_history_command_replays_s0"
    bar = MacBreadcrumbBar(deep_path)
    qtbot.addWidget(bar)
    bar.resize(160, 28)
    bar._update_layout_for_width(160)

    seg_buttons = bar.findChildren(SegmentButton)
    tail_btn = seg_buttons[-1]
    # In 160px, the long directory name must be truncated with ellipsis
    assert "…" in tail_btn.text() or "..." in tail_btn.text()
    assert tail_btn.text() != "test_history_command_replays_s0"
    # Full name and path preserved in tooltip
    assert "test_history_command_replays_s0" in tail_btn.toolTip()


def test_breadcrumb_intermediate_segments_visible_when_ample_space(qtbot):
    """Verify intermediate segments are all displayed when space is ample."""
    from atbcmder.ui.breadcrumb_bar import SegmentButton, EllipsisButton

    bar = MacBreadcrumbBar("/Users/brainzhang/Default")
    qtbot.addWidget(bar)
    bar.resize(800, 28)
    bar._update_layout_for_width(800)

    # No ellipsis should be present
    assert len(bar.findChildren(EllipsisButton)) == 0

    # All segments must be present
    seg_buttons = bar.findChildren(SegmentButton)
    button_texts = [b.text() for b in seg_buttons]
    assert button_texts == ["/", "Users", "brainzhang", "Default"]



def test_splitter_resize_with_deep_path_panel(qtbot):
    """Verify that a FilePanel with a deep path does not block QSplitter resizing."""
    from PySide6.QtWidgets import QSplitter

    deep_path = "/private/var/folders/j2/h7kjxd5937jf7bbm5mqpmph40000gn/T/pytest-of-brainzhang/pytest-551/test_history_command_replays_s0"
    p1 = FilePanel("/")
    p2 = FilePanel(deep_path)
    splitter = QSplitter(Qt.Orientation.Horizontal)
    qtbot.addWidget(splitter)
    splitter.addWidget(p1)
    splitter.addWidget(p2)
    splitter.resize(1000, 600)
    splitter.show()
    qtbot.waitExposed(splitter)

    # Panel minimumSizeHint must not be inflated by deep path
    assert p2.minimumSizeHint().width() <= 200

    # Sizing p1 to 800 and p2 to 200 must succeed
    splitter.setSizes([800, 200])
    sizes = splitter.sizes()
    assert sizes[0] >= 750
    assert sizes[1] <= 250


def test_cascade_menu_shift_left_near_screen_right(qtbot, tmp_path):
    """Verify that when cascading columns reach screen right edge, the menu shifts left."""
    from atbcmder.ui.breadcrumb_bar import BreadcrumbFolderMenu
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    root = tmp_path / "CascadeTest"
    root.mkdir()
    d1 = root / "Level1"
    d1.mkdir()
    d2 = d1 / "Level2"
    d2.mkdir()
    d3 = d2 / "Level3"
    d3.mkdir()
    d4 = d3 / "Level4"
    d4.mkdir()
    d_empty = root / "Empty"
    d_empty.mkdir()

    menu = BreadcrumbFolderMenu(str(root))
    qtbot.addWidget(menu)

    screen = menu.screen() or QApplication.primaryScreen()
    avail_geom = screen.availableGeometry()

    # Position menu very close to the right edge of screen (150px away from right edge)
    start_x = avail_geom.right() - 220
    menu.set_origin_pos(QPoint(start_x, 100))
    menu.move(start_x, 100)
    menu.show()
    qtbot.waitExposed(menu)

    assert len(menu._columns) == 1
    col0 = menu._columns[0][0]
    assert col0.count() == 2

    item_level1 = None
    item_empty = None
    for i in range(col0.count()):
        if col0.item(i).text() == "Level1":
            item_level1 = col0.item(i)
        elif col0.item(i).text() == "Empty":
            item_empty = col0.item(i)
    assert item_level1 is not None
    assert item_empty is not None

    # Hover Level1 -> column 2 opens
    menu._on_item_entered(item_level1, 0)
    assert len(menu._columns) == 2

    # Hover Level2 -> column 3 opens
    col1 = menu._columns[1][0]
    item2 = col1.item(0)
    menu._on_item_entered(item2, 1)
    assert len(menu._columns) == 3

    # The menu must have shifted to the left to avoid screen right boundary overflow
    assert menu.x() < start_x
    assert menu.geometry().right() <= avail_geom.right()

    # Hover back to level 0 Level1 -> column 2 (Level2) must be closed, leaving 2 columns
    menu._on_item_entered(item_level1, 0)
    assert len(menu._columns) == 2
    assert menu.width() < 600

    # Hover Empty folder in level 0 -> closes column 1 as well, leaving only column 0
    menu._on_item_entered(item_empty, 0)
    assert len(menu._columns) == 1
    assert menu.width() < 400


def test_cascade_menu_horizontal_scroll_on_overflow(qtbot, tmp_path):
    """Verify horizontal scroll area activates and auto-scrolls when columns exceed screen width."""
    from atbcmder.ui.breadcrumb_bar import BreadcrumbFolderMenu
    from PySide6.QtCore import QPoint

    root = tmp_path / "OverflowRoot"
    root.mkdir()
    curr = root
    for i in range(10):
        curr = curr / f"DeepSubDir_{i}"
        curr.mkdir()

    menu = BreadcrumbFolderMenu(str(root))
    qtbot.addWidget(menu)
    menu.set_origin_pos(QPoint(50, 100))
    menu.move(50, 100)
    menu.show()
    qtbot.waitExposed(menu)

    # Expand down 6 levels
    for level in range(6):
        curr_col = menu._columns[level][0]
        if curr_col.count() > 0:
            menu._on_item_entered(curr_col.item(0), level)

    assert len(menu._columns) >= 4
    # Check that scroll area contains the container and width does not overflow screen
    screen = menu.screen() or QApplication.primaryScreen()
    avail_geom = screen.availableGeometry()
    assert menu.geometry().right() <= avail_geom.right()
    assert menu.width() <= avail_geom.width()


def test_parse_path_segments_cross_platform():
    """Verify path parsing handles POSIX, Windows drive letters, VFS, and empty paths."""
    from atbcmder.ui.breadcrumb_bar import _parse_path_segments

    # POSIX normal
    posix_segs = _parse_path_segments("/Users/test/Documents")
    assert posix_segs == [
        ("/", "/"),
        ("/Users", "Users"),
        ("/Users/test", "test"),
        ("/Users/test/Documents", "Documents"),
    ]

    # POSIX root
    assert _parse_path_segments("/") == [("/", "/")]

    # Empty
    assert _parse_path_segments("") == [("/", "/")]

    # VFS
    assert _parse_path_segments("vfs://archive.zip/inner") == [
        ("vfs://archive.zip/inner", "vfs://archive.zip/inner")
    ]

    # Windows drive paths (must not prepend '/')
    win_segs = _parse_path_segments("C:\\Users\\test")
    assert win_segs == [
        ("C:\\", "C:\\"),
        ("C:\\Users", "Users"),
        ("C:\\Users\\test", "test"),
    ]

    # Windows drive root
    win_root = _parse_path_segments("C:\\")
    assert win_root == [("C:\\", "C:\\")]


def test_breadcrumb_segment_context_menu(qtbot, monkeypatch):
    """Verify right-click context menu on segment button: Copy Path, Open in New Tab, Terminal, Finder."""
    monkeypatch.setattr("sys.platform", "darwin")  # the Finder label is macOS-only
    from atbcmder.ui.breadcrumb_bar import SegmentButton, MacBreadcrumbBar
    from PySide6.QtGui import QAction

    bar = MacBreadcrumbBar("/Users/test/Documents")
    qtbot.addWidget(bar)
    bar.show()

    seg_buttons = bar.findChildren(SegmentButton)
    assert len(seg_buttons) >= 2
    target_btn = seg_buttons[-1]
    assert target_btn.full_path == "/Users/test/Documents"

    menu = target_btn.create_context_menu()
    actions = [a for a in menu.actions() if not a.isSeparator()]
    action_texts = [a.text() for a in actions]
    assert "Copy Path" in action_texts
    assert "Open in New Tab" in action_texts
    assert "Open in Terminal" in action_texts
    assert "Reveal in Finder" in action_texts

    # 1. Test Copy Path
    copy_act = next(a for a in actions if a.text() == "Copy Path")
    QApplication.clipboard().clear()
    copy_act.trigger()
    assert QApplication.clipboard().text() == "/Users/test/Documents"

    # 2. Test Open in New Tab via SegmentButton -> MacBreadcrumbBar
    new_tab_signals = []
    bar.open_in_new_tab_requested.connect(lambda p: new_tab_signals.append(p))
    new_tab_act = next(a for a in actions if a.text() == "Open in New Tab")
    new_tab_act.trigger()
    assert new_tab_signals == ["/Users/test/Documents"]

    # 3. Test Open in Terminal & Reveal in Finder invocation
    term_called = []
    finder_called = []
    monkeypatch.setattr("atbcmder.ui.breadcrumb_bar._open_terminal", lambda p: term_called.append(p))
    monkeypatch.setattr("atbcmder.ui.breadcrumb_bar._reveal_in_finder", lambda p: finder_called.append(p))

    term_act = next(a for a in actions if a.text() == "Open in Terminal")
    term_act.trigger()
    assert term_called == ["/Users/test/Documents"]

    reveal_act = next(a for a in actions if a.text() == "Reveal in Finder")
    reveal_act.trigger()
    assert finder_called == ["/Users/test/Documents"]


def test_breadcrumb_ellipsis_menu_tooltips(qtbot):
    """Verify tooltips are enabled on the ellipsis popup menu and match full paths."""
    from atbcmder.ui.breadcrumb_bar import EllipsisButton

    ell_btn = EllipsisButton()
    qtbot.addWidget(ell_btn)
    ell_btn.collapsed_segments = [
        ("/Users", "Users"),
        ("/Users/test", "test"),
        ("/Users/test/Projects", "Projects"),
    ]

    menu = ell_btn.create_menu()
    assert menu.toolTipsVisible() is True

    actions = menu.actions()
    assert len(actions) == 3
    assert actions[0].text() == "Users"
    assert actions[0].toolTip() == "/Users"
    assert actions[1].text() == "test"
    assert actions[1].toolTip() == "/Users/test"
    assert actions[2].text() == "Projects"
    assert actions[2].toolTip() == "/Users/test/Projects"


def test_cascade_menu_bottom_boundary_occlusion(qtbot, tmp_path):
    """Verify that when the cascade menu would overflow the bottom screen edge, it repositions upward."""
    from atbcmder.ui.breadcrumb_bar import BreadcrumbFolderMenu
    from PySide6.QtCore import QPoint

    root = tmp_path / "BottomTest"
    root.mkdir()
    for i in range(12):
        (root / f"Sub_{i}").mkdir()

    menu = BreadcrumbFolderMenu(str(root))
    qtbot.addWidget(menu)

    screen = menu.screen() or QApplication.primaryScreen()
    avail_geom = screen.availableGeometry()

    # Anchor menu close to the bottom of the screen (e.g. 50px above bottom edge)
    start_y = avail_geom.bottom() - 50
    menu.set_origin_pos(QPoint(100, start_y))
    menu.move(100, start_y)
    menu.show()
    qtbot.waitExposed(menu)

    # Verify menu geometry is clamped within available screen bounds
    assert menu.geometry().bottom() <= avail_geom.bottom() - 10
    assert menu.y() >= avail_geom.top() + 10
    # Because target_h is > 50, the menu must have shifted upward
    assert menu.y() < start_y






def test_system_icon_falls_back_when_provider_returns_null(qtbot, monkeypatch):
    """macOS 12 x86: QFileIconProvider may yield null icons; callers must not."""
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QFileIconProvider
    from atbcmder.core import fs_icons

    class NullProvider(QFileIconProvider):
        def icon(self, *args):
            return QIcon()

    monkeypatch.setattr(fs_icons, "_shared_icon_provider", NullProvider())
    assert not fs_icons.system_icon(True).isNull()
    assert not fs_icons.system_icon(False).isNull()
