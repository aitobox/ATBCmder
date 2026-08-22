"""
Tests for the thumbnail view feature.
"""
import os
import tempfile
import struct
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt, QModelIndex

from atbcmder.ui.thumbnail_view import ThumbnailView
from atbcmder.core.fs_model import FileSystemModel, FileEntry
from atbcmder.ui.file_panel import FilePanelTab, FilePanel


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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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

    with patch('atbcmder.core.config.Config.get', side_effect=mock_get):
        window = MainWindow()
        qtbot.addWidget(window)

        # Wait for models to load
        for panel in [window.left_panel, window.right_panel]:
            model = panel.current_model()
            qtbot.waitUntil(lambda m=model: len(m.entries) > 0, timeout=5000)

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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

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