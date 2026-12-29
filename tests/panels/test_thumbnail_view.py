"""
Tests for the thumbnail view feature.
"""
import pytest
from PySide6.QtCore import Qt

from atbcmder.ui.thumbnail_view import ThumbnailView
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.ui.file_panel import FilePanelTab, FilePanel

DEFAULT_WAIT_TIMEOUT = 15000


@pytest.fixture
def temp_dir_with_images(tmp_path):
    """Create a temp directory with a small PNG file."""
    png_path = tmp_path / "test.png"

    # Minimal valid PNG: 1x1 red pixel
    png_header = b"\x89PNG\r\n\x1a\n"
    ihdr = (
        b"\x00\x00\x00\rIHDR"
        b"\x00\x00\x00\x01"  # width
        b"\x00\x00\x00\x01"  # height
        b"\x08\x02\x00\x00\x00"  # bit depth, color type, compression, filter, interlace
        b"\x90wS\xde"  # CRC
    )
    idat = (
        b"\x00\x00\x00\x0cIDAT"
        b"\x08\xd7c\xf8\xcf\xc0\x00\x00\x00\x03\x00\x01"
        b"\x82\xa9\xacr"  # CRC
    )
    iend = b"\x00\x00\x00\x00IEND\xaeB`\x82"
    png_path.write_bytes(png_header + ihdr + idat + iend)

    non_img = tmp_path / "readme.txt"
    non_img.write_text("hello")

    subdir = tmp_path / "subfolder"
    subdir.mkdir()

    return tmp_path


def _cleanup_model(model):
    """Shutdown background loader threads to avoid segfault."""
    model.shutdown()


def _cleanup_panel(panel):
    """Wait for all tab loaders to finish."""
    for tab in panel.tabs:
        _cleanup_model(tab.model)


def test_thumbnail_view_creation(qtbot, temp_dir_with_images):
    """ThumbnailView can be created with a FileSystemModel."""
    model = FileSystemModel()
    model.navigate_to(str(temp_dir_with_images), push_history=False)
    view = ThumbnailView(model)
    qtbot.addWidget(view)
    assert view.viewMode() == ThumbnailView.ViewMode.IconMode
    _cleanup_model(model)


def test_thumbnail_view_signals_exist(qtbot):
    """ThumbnailView has the same signals as FileTableView."""
    model = FileSystemModel()
    view = ThumbnailView(model)
    qtbot.addWidget(view)
    assert hasattr(view, "activated_entry")
    assert hasattr(view, "space_pressed")
    assert hasattr(view, "files_dropped")
    _cleanup_model(model)


def test_fs_model_thumbnail_mode_off(qtbot, temp_dir_with_images):
    """Without thumbnail mode, DecorationRole returns system file icon (QIcon)."""
    from PySide6.QtGui import QIcon
    model = FileSystemModel()
    model.navigate_to(str(temp_dir_with_images), push_history=False)
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    png_row = None
    for i, e in enumerate(model.entries):
        if e.name == "test.png":
            png_row = i
            break
    assert png_row is not None

    idx = model.index(png_row, 0)
    icon = model.data(idx, Qt.ItemDataRole.DecorationRole)
    assert icon is not None
    assert isinstance(icon, QIcon)
    _cleanup_model(model)


def test_fs_model_thumbnail_mode_on(qtbot, temp_dir_with_images):
    """With thumbnail mode enabled, image files return thumbnail QIcon."""
    from PySide6.QtGui import QIcon
    model = FileSystemModel()
    model.navigate_to(str(temp_dir_with_images), push_history=False)
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    model.set_thumbnail_mode(True)

    png_row = None
    for i, e in enumerate(model.entries):
        if e.name == "test.png":
            png_row = i
            break
    assert png_row is not None

    idx = model.index(png_row, 0)
    icon = model.data(idx, Qt.ItemDataRole.DecorationRole)
    assert icon is not None
    assert isinstance(icon, QIcon)
    assert not icon.isNull()
    _cleanup_model(model)


def test_thumbnail_mode_non_image_returns_icon(qtbot, temp_dir_with_images):
    """Non-image files still get system icon in thumbnail mode."""
    from PySide6.QtGui import QIcon
    model = FileSystemModel()
    model.navigate_to(str(temp_dir_with_images), push_history=False)
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    model.set_thumbnail_mode(True)

    txt_row = None
    for i, e in enumerate(model.entries):
        if e.name == "readme.txt":
            txt_row = i
            break
    assert txt_row is not None

    idx = model.index(txt_row, 0)
    icon = model.data(idx, Qt.ItemDataRole.DecorationRole)
    assert icon is not None
    assert isinstance(icon, QIcon)
    _cleanup_model(model)


def test_thumbnail_mode_directory_returns_icon(qtbot, temp_dir_with_images):
    """Directories get system icon in thumbnail mode, not a thumbnail."""
    from PySide6.QtGui import QIcon
    model = FileSystemModel()
    model.navigate_to(str(temp_dir_with_images), push_history=False)
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    model.set_thumbnail_mode(True)

    dir_row = None
    for i, e in enumerate(model.entries):
        if e.name == "subfolder":
            dir_row = i
            break
    assert dir_row is not None

    idx = model.index(dir_row, 0)
    icon = model.data(idx, Qt.ItemDataRole.DecorationRole)
    assert icon is not None
    assert isinstance(icon, QIcon)
    _cleanup_model(model)


def test_file_panel_tab_view_switching(qtbot, temp_dir_with_images):
    """FilePanelTab can switch between table and thumbnail views."""
    tab = FilePanelTab(str(temp_dir_with_images))
    qtbot.addWidget(tab)

    assert tab.stacked.currentIndex() == tab.table_idx
    assert tab.view is tab.table_view

    tab.set_thumbnail_view(True)
    assert tab.stacked.currentIndex() == tab.thumb_idx
    assert tab.view is tab.thumb_view
    assert tab.model._thumbnail_mode is True

    tab.set_thumbnail_view(False)
    assert tab.stacked.currentIndex() == tab.table_idx
    assert tab.view is tab.table_view
    assert tab.model._thumbnail_mode is False
    _cleanup_model(tab.model)


def test_file_panel_set_thumbnail_view(qtbot, temp_dir_with_images):
    """FilePanel.set_thumbnail_view sets thumbnail mode on active tab."""
    panel = FilePanel(str(temp_dir_with_images))
    qtbot.addWidget(panel)

    model = panel.current_model()
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    panel.set_thumbnail_view(True)
    assert panel.current_tab().is_thumbnail_view() is True
    assert panel.current_tab().stacked.currentIndex() == panel.current_tab().thumb_idx
    assert panel.current_tab().model._thumbnail_mode is True

    panel.set_thumbnail_view(False)
    assert panel.current_tab().is_thumbnail_view() is False
    assert panel.current_tab().stacked.currentIndex() == panel.current_tab().table_idx
    assert panel.current_tab().model._thumbnail_mode is False
    _cleanup_panel(panel)


def test_new_tab_defaults_to_columns_view(qtbot, temp_dir_with_images):
    """New tabs created without state default to standard Columns view."""
    panel = FilePanel(str(temp_dir_with_images))
    qtbot.addWidget(panel)

    model = panel.current_model()
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    panel.set_thumbnail_view(True)
    assert panel.current_tab().is_thumbnail_view() is True

    panel.add_tab(str(temp_dir_with_images))

    new_tab = panel.tabs[-1]
    assert new_tab.is_columns_view() is True
    assert new_tab.is_thumbnail_view() is False
    assert new_tab.stacked.currentIndex() == new_tab.table_idx
    assert new_tab.model._thumbnail_mode is False
    _cleanup_panel(panel)


def test_cmd_thumbnails_view_active_panel_only(qtbot, temp_dir_with_images, monkeypatch):
    """cmd_ThumbnailsView should only affect the active panel's active tab, not both."""
    from atbcmder.ui.main_window import MainWindow
    from unittest.mock import patch

    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *args, **kwargs: None)
    temp_dir = str(temp_dir_with_images)

    def mock_get(section, option=None, default=None):
        if option and "path" in option:
            return temp_dir
        if isinstance(section, str) and "path" in section:
            return temp_dir
        return default

    with patch('atbcmder.core.config.Config.get', side_effect=mock_get), \
         patch('atbcmder.core.session_manager.SessionManager.load', return_value=None):
        window = MainWindow()
        qtbot.addWidget(window)

        # Wait for models to load
        for panel in [window.left_panel, window.right_panel]:
            model = panel.current_model()
            qtbot.waitUntil(lambda m=model: len(m.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

        # Left panel is active by default
        assert window.active_panel is window.left_panel

        # Enable thumbnails via command — should only affect left panel's active tab
        window.cmd_ThumbnailsView(True)
        assert window.left_panel.current_tab().is_thumbnail_view() is True
        assert window.right_panel.current_tab().is_thumbnail_view() is False

        # Switch active panel to right
        window._set_active_panel(window.right_panel)

        # Enable thumbnails — should only affect right panel's active tab
        window.cmd_ThumbnailsView(True)
        assert window.left_panel.current_tab().is_thumbnail_view() is True  # stays from before
        assert window.right_panel.current_tab().is_thumbnail_view() is True

        # Disable thumbnails on right panel
        window.cmd_ThumbnailsView(False)
        assert window.left_panel.current_tab().is_thumbnail_view() is True  # still on
        assert window.right_panel.current_tab().is_thumbnail_view() is False

        for panel in [window.left_panel, window.right_panel]:
            _cleanup_panel(panel)

def test_thumbnail_view_shift_page_down(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.thumbnail_view import ThumbnailView

    for i in range(20):
        (tmp_path / f"thumb_file_{i:02d}.jpg").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    thumb.setCurrentIndex(model.index(0, 0))

    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.ShiftModifier)
    thumb.keyPressEvent(event)

    assert len(model.selected_indices) > 1
    _cleanup_model(model)


def test_thumbnail_view_arrow_keys_navigation(qtbot, tmp_path):
    """Down arrow moves down in 2D grid layout, not right."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.thumbnail_view import ThumbnailView

    for i in range(20):
        (tmp_path / f"thumb_file_{i:02d}.jpg").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    thumb.setCurrentIndex(model.index(0, 0))
    assert thumb.currentIndex().row() == 0

    # Down arrow -> should move to next row in grid (e.g. index > 1 for multi-column grid)
    event_down = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
    thumb.keyPressEvent(event_down)
    row_after_down = thumb.currentIndex().row()
    assert row_after_down > 1, f"Expected Down arrow to move down in 2D grid (row > 1), got {row_after_down}"

    # Right arrow -> should move right by 1 item in grid
    event_right = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
    thumb.keyPressEvent(event_right)
    assert thumb.currentIndex().row() == row_after_down + 1

    # Up arrow -> should move up in 2D grid (back to row 0)
    event_up = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier)
    thumb.keyPressEvent(event_up)
    assert thumb.currentIndex().row() == 1

    # Left arrow -> should move left by 1 item in grid
    event_left = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier)
    thumb.keyPressEvent(event_left)
    assert thumb.currentIndex().row() == 0

    _cleanup_model(model)


def test_thumbnail_view_cmd_ctrl_click_selection(qtbot, tmp_path):
    """Cmd+Click and Ctrl+Click toggle selection of multiple items."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(5):
        (tmp_path / f"file_{i:02d}.png").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.space_pressed.connect(model.toggle_selection)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    rect1 = thumb.visualRect(model.index(1, 0))
    rect2 = thumb.visualRect(model.index(2, 0))
    pos1 = QPointF(rect1.center())
    pos2 = QPointF(rect2.center())

    # Ctrl+Click on row 1
    ev_press1 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos1, pos1, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier)
    thumb.mousePressEvent(ev_press1)
    assert 1 in model.selected_indices

    # Cmd+Click on row 2 (MetaModifier on macOS)
    ev_press2 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos2, pos2, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.MetaModifier)
    thumb.mousePressEvent(ev_press2)
    assert 2 in model.selected_indices
    assert 1 in model.selected_indices
    assert len(model.selected_indices) == 2

    # Cmd+Click on row 1 again -> deselects row 1, keeps row 2
    thumb.mousePressEvent(ev_press1)
    assert 1 not in model.selected_indices
    assert 2 in model.selected_indices

    _cleanup_model(model)


def test_thumbnail_view_shift_click_range_selection(qtbot, tmp_path):
    """Shift+Click selects continuous range of items from anchor."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(6):
        (tmp_path / f"file_{i:02d}.png").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.space_pressed.connect(model.toggle_selection)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    pos1 = QPointF(thumb.visualRect(model.index(1, 0)).center())
    pos4 = QPointF(thumb.visualRect(model.index(4, 0)).center())

    # Normal click on row 1 sets anchor
    ev_press1 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos1, pos1, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    thumb.mousePressEvent(ev_press1)

    # Shift+Click on row 4
    ev_shift4 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos4, pos4, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    thumb.mousePressEvent(ev_shift4)

    assert {1, 2, 3, 4}.issubset(model.selected_indices)

    _cleanup_model(model)


def test_thumbnail_view_shift_click_batch_deselect(qtbot, tmp_path):
    """Shift+Click on an already-selected anchor deselects range of items in thumbnail view."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(6):
        (tmp_path / f"file_{i:02d}.png").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.space_pressed.connect(model.toggle_selection)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    # Pre-select rows 1, 2, 3, 4
    model.select_indices({1, 2, 3, 4})
    assert {1, 2, 3, 4}.issubset(model.selected_indices)

    thumb._anchor_row = 1
    thumb.setCurrentIndex(model.index(1, 0))

    # Shift+Click on row 3: anchor 1 is selected, so [1..3] should be deselected
    pos3 = QPointF(thumb.visualRect(model.index(3, 0)).center())
    ev_shift3 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos3, pos3, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    thumb.mousePressEvent(ev_shift3)

    assert 1 not in model.selected_indices
    assert 2 not in model.selected_indices
    assert 3 not in model.selected_indices
    assert 4 in model.selected_indices

    _cleanup_model(model)



def test_thumbnail_view_background_click_deselects(qtbot, tmp_path):
    """Clicking empty background without modifiers deselects all items."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(4):
        (tmp_path / f"file_{i:02d}.png").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.space_pressed.connect(model.toggle_selection)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    model.select_all()
    assert len(model.selected_indices) >= 4

    # Click in bottom-right corner (empty background)
    empty_pos = QPointF(380, 280)
    ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, empty_pos, empty_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    thumb.mousePressEvent(ev)

    assert len(model.selected_indices) == 0

    _cleanup_model(model)


def test_thumbnail_view_rubberband_drag_selection(qtbot, tmp_path):
    """Dragging on empty canvas draws a rubberband and selects items within rectangle."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(6):
        (tmp_path / f"file_{i:02d}.png").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.space_pressed.connect(model.toggle_selection)
    thumb.resize(500, 400)
    thumb.show()
    qtbot.addWidget(thumb)

    r1 = thumb.visualRect(model.index(1, 0))
    r2 = thumb.visualRect(model.index(2, 0))

    # Start rubberband from empty top-left edge
    start_pos = QPointF(0, 0)
    press_ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, start_pos, start_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    thumb.mousePressEvent(press_ev)
    assert thumb._rubberband_active is True

    # Move to enclose r1 and r2
    end_pos = QPointF(max(r1.right(), r2.right()) + 5, max(r1.bottom(), r2.bottom()) + 5)
    move_ev = QMouseEvent(QMouseEvent.Type.MouseMove, end_pos, end_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    thumb.mouseMoveEvent(move_ev)

    assert 1 in model.selected_indices
    assert 2 in model.selected_indices

    # Release mouse
    release_ev = QMouseEvent(QMouseEvent.Type.MouseButtonRelease, end_pos, end_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    thumb.mouseReleaseEvent(release_ev)
    assert thumb._rubberband_active is False
    assert 1 in model.selected_indices

    _cleanup_model(model)


def test_thumbnail_view_shift_arrows_selection(qtbot, tmp_path):
    """Shift + Arrow keys extend selection."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    for i in range(10):
        (tmp_path / f"file_{i:02d}.png").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.space_pressed.connect(model.toggle_selection)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    thumb.setCurrentIndex(model.index(1, 0))

    # Shift + Right
    ev_right = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    thumb.keyPressEvent(ev_right)
    assert {1, 2}.issubset(model.selected_indices)

    # Shift + Right again
    thumb.keyPressEvent(ev_right)
    assert {1, 2, 3}.issubset(model.selected_indices)

    _cleanup_model(model)


def test_thumbnail_view_shift_home_end_selection(qtbot, tmp_path):
    """Shift + End / Shift + Home select range to boundary."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    for i in range(8):
        (tmp_path / f"file_{i:02d}.png").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(
        lambda: len(model.entries) >= 9 and (model._loader is None or not model._loader.isRunning()),
        timeout=DEFAULT_WAIT_TIMEOUT,
    )

    thumb = ThumbnailView(model)
    thumb.space_pressed.connect(model.toggle_selection)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    thumb.setCurrentIndex(model.index(2, 0))

    # Shift + End (from row 2 through row 8)
    ev_end = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.ShiftModifier)
    thumb.keyPressEvent(ev_end)
    for r in range(2, 8):
        assert r in model.selected_indices

    # Clear and move to 5
    model.deselect_all()
    thumb.setCurrentIndex(model.index(5, 0))

    # Shift + Home (row 0 is "..", so selectable rows are 1..5)
    ev_home = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.ShiftModifier)
    thumb.keyPressEvent(ev_home)
    for r in range(1, 6):
        assert r in model.selected_indices

    _cleanup_model(model)


def test_thumbnail_item_delegate_paint_selected(qtbot, tmp_path):
    """ThumbnailItemDelegate renders selected state with card highlight and badge."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPixmap, QPainter
    from PySide6.QtWidgets import QStyleOptionViewItem
    from atbcmder.ui.delegates import ThumbnailItemDelegate

    (tmp_path / "test.png").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    qtbot.addWidget(thumb)

    model.toggle_selection(1)
    assert 1 in model.selected_indices

    delegate = ThumbnailItemDelegate(thumb)
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 100, 100)
    option.widget = thumb

    pix = QPixmap(100, 100)
    painter = QPainter(pix)
    try:
        delegate.paint(painter, option, model.index(1, 0))
    finally:
        painter.end()

    assert not pix.isNull()
    _cleanup_model(model)


def test_thumbnail_view_right_click_immediate(qtbot, tmp_path):
    """Right click on thumbnail item immediately shows context menu without altering selection."""
    from PySide6.QtCore import Qt

    (tmp_path / "test1.png").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    qtbot.addWidget(thumb)

    window = thumb.window()
    context_menu_called = False
    context_menu_background = None

    def mock_show(pos, panel=None, background=False, *args, **kwargs):
        nonlocal context_menu_called, context_menu_background
        context_menu_called = True
        context_menu_background = background

    window.show_context_menu = mock_show

    space_pressed_calls = []
    thumb.space_pressed.connect(lambda row: space_pressed_calls.append(row))

    idx = model.index(1, 0)
    rect = thumb.visualRect(idx)
    center = rect.center()

    qtbot.mousePress(thumb.viewport(), Qt.MouseButton.RightButton, pos=center)
    qtbot.mouseRelease(thumb.viewport(), Qt.MouseButton.RightButton, pos=center)

    assert context_menu_called is True
    assert context_menu_background is False
    assert len(space_pressed_calls) == 0
    assert thumb.currentIndex().row() == 1
    _cleanup_model(model)


def test_thumbnail_view_right_click_background(qtbot, tmp_path):
    """Right click on thumbnail viewport background immediately shows background context menu."""
    from PySide6.QtCore import Qt, QPoint

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 1, timeout=DEFAULT_WAIT_TIMEOUT)

    thumb = ThumbnailView(model)
    thumb.resize(400, 300)
    qtbot.addWidget(thumb)

    window = thumb.window()
    context_menu_called = False
    context_menu_background = None

    def mock_show(pos, panel=None, background=False, *args, **kwargs):
        nonlocal context_menu_called, context_menu_background
        context_menu_called = True
        context_menu_background = background

    window.show_context_menu = mock_show

    empty_pos = QPoint(350, 250)
    qtbot.mousePress(thumb.viewport(), Qt.MouseButton.RightButton, pos=empty_pos)
    qtbot.mouseRelease(thumb.viewport(), Qt.MouseButton.RightButton, pos=empty_pos)

    assert context_menu_called is True
    assert context_menu_background is True
    _cleanup_model(model)


def test_thumbnail_view_mixed_entries_uniform_visual_rect(qtbot, tmp_path):
    """Mixed folders, category files, extension-less files, and aspect-ratio images share one card size."""
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QStyleOptionViewItem

    (tmp_path / "alpha_folder").mkdir()
    (tmp_path / "archive.zip").write_bytes(b"zip")
    (tmp_path / "readme.txt").write_text("hello")
    (tmp_path / "Makefile").write_text("all:\n")

    wide = QImage(200, 60, QImage.Format.Format_RGB32)
    wide.fill(QColor(220, 80, 80))
    wide.save(str(tmp_path / "wide.png"), "PNG")

    tall = QImage(60, 200, QImage.Format.Format_RGB32)
    tall.fill(QColor(80, 120, 220))
    tall.save(str(tmp_path / "tall.png"), "PNG")

    model = FileSystemModel()
    model.set_thumbnail_mode(True)
    model.navigate_to(str(tmp_path), push_history=False)
    qtbot.waitUntil(
        lambda: model.rowCount() >= 7 and (model._loader is None or not model._loader.isRunning()),
        timeout=DEFAULT_WAIT_TIMEOUT,
    )

    thumb = ThumbnailView(model)
    thumb.resize(700, 500)
    thumb.show()
    qtbot.addWidget(thumb)

    # Trigger thumbnail requests and wait for both PNGs to finish decoding.
    for r in range(model.rowCount()):
        model.data(model.index(r, 0), Qt.ItemDataRole.DecorationRole)
    qtbot.waitUntil(
        lambda: all(
            model._thumb_mgr is not None
            and model._thumb_mgr.cached_icon(
                str(tmp_path / name),
                96,
                (tmp_path / name).stat().st_mtime,
            )
            is not None
            for name in ("wide.png", "tall.png")
        ),
        timeout=DEFAULT_WAIT_TIMEOUT,
    )
    thumb.doItemsLayout()

    opt = QStyleOptionViewItem()
    thumb.initViewItemOption(opt)
    delegate = thumb.itemDelegate()
    expected = delegate.sizeHint(opt, model.index(0, 0))
    assert expected.height() >= thumb._current_thumb_size

    for r in range(model.rowCount()):
        vr = thumb.visualRect(model.index(r, 0))
        assert vr.size() == expected, (
            f"Row {r} ({model.entry_at(r).name}) visualRect {vr.size()} != {expected}"
        )
    _cleanup_model(model)


def test_thumbnail_view_zoom_updates_uniform_card_sizes(qtbot, tmp_path):
    """Zooming ThumbnailView updates gridSize and keeps all visualRect sizes uniform."""
    from PySide6.QtWidgets import QStyleOptionViewItem

    (tmp_path / "folder").mkdir()
    (tmp_path / "archive.zip").write_bytes(b"zip")
    (tmp_path / "note.txt").write_text("hi")

    model = FileSystemModel()
    model.set_thumbnail_mode(True)
    model.navigate_to(str(tmp_path), push_history=False)
    qtbot.waitUntil(
        lambda: model.rowCount() >= 4 and (model._loader is None or not model._loader.isRunning()),
        timeout=DEFAULT_WAIT_TIMEOUT,
    )

    thumb = ThumbnailView(model)
    thumb.resize(700, 500)
    thumb.show()
    qtbot.addWidget(thumb)

    opt = QStyleOptionViewItem()
    delegate = thumb.itemDelegate()

    thumb.set_thumbnail_size(48)
    thumb.initViewItemOption(opt)
    small_expected = delegate.sizeHint(opt, model.index(0, 0))
    small_grid = thumb.gridSize()

    thumb.set_thumbnail_size(160)
    thumb.initViewItemOption(opt)
    large_expected = delegate.sizeHint(opt, model.index(0, 0))
    large_grid = thumb.gridSize()

    assert large_grid.width() > small_grid.width()
    assert large_grid.height() > small_grid.height()
    assert large_expected.height() > small_expected.height()
    for r in range(model.rowCount()):
        assert thumb.visualRect(model.index(r, 0)).size() == large_expected
    _cleanup_model(model)


def test_thumbnail_delegate_optical_icon_sizing_ratios(qtbot, tmp_path):
    """System icons are slightly scaled down and category icons enlarged harmoniously."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
    from PySide6.QtWidgets import QStyleOptionViewItem
    from atbcmder.ui.delegates import ThumbnailItemDelegate

    (tmp_path / "folder").mkdir()
    (tmp_path / "archive.zip").write_bytes(b"zip")
    img = QImage(160, 90, QImage.Format.Format_RGB32)
    img.fill(QColor(40, 180, 100))
    img.save(str(tmp_path / "photo.png"), "PNG")

    model = FileSystemModel()
    model.set_thumbnail_mode(True)
    model.navigate_to(str(tmp_path), push_history=False)
    qtbot.waitUntil(
        lambda: model.rowCount() >= 4 and (model._loader is None or not model._loader.isRunning()),
        timeout=DEFAULT_WAIT_TIMEOUT,
    )

    thumb = ThumbnailView(model)
    qtbot.addWidget(thumb)
    delegate = ThumbnailItemDelegate(thumb)

    preview_box = 82
    sys_target = delegate.icon_target_size(preview_box, "system")
    cat_target = delegate.icon_target_size(preview_box, "category")
    thumb_target = delegate.icon_target_size(preview_box, "thumbnail")

    assert sys_target < preview_box
    assert cat_target >= int(preview_box * 0.65)
    assert thumb_target == preview_box

    opt = QStyleOptionViewItem()
    thumb.initViewItemOption(opt)
    card_size = delegate.sizeHint(opt, model.index(0, 0))
    opt.rect = QRect(0, 0, card_size.width(), card_size.height())

    pix = QPixmap(card_size)
    for r in range(model.rowCount()):
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        try:
            delegate.paint(painter, opt, model.index(r, 0))
        finally:
            painter.end()
        assert not pix.isNull()
    _cleanup_model(model)