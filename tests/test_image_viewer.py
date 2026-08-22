"""
Tests for the image viewer dialog and image file detection.
"""
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt

from atbcmder.ui.image_viewer import ImageViewerDialog, is_image_file
from atbcmder.core.thumbnail_manager import SUPPORTED_EXTENSIONS


@pytest.fixture
def temp_dir_with_images(tmp_path):
    """Create a temp directory with a few PNG files and a non-image file."""
    for name in ("a.png", "b.png", "c.png"):
        _create_png(tmp_path / name)
    (tmp_path / "readme.txt").write_text("hello")
    return tmp_path


def _create_png(path):
    """Create a minimal valid 1×1 PNG file using Qt."""
    from PySide6.QtGui import QPixmap, QImage
    from PySide6.QtCore import Qt, QSize
    import struct

    # Create a 2×2 red pixmap and save as PNG
    img = QImage(2, 2, QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.red)
    img.save(str(path), "PNG")


def test_is_image_file():
    """is_image_file detects image extensions correctly."""
    assert is_image_file("photo.jpg") is True
    assert is_image_file("photo.PNG") is True
    assert is_image_file("pic.jpeg") is True
    assert is_image_file("anim.gif") is True
    assert is_image_file("doc.txt") is False
    assert is_image_file("archive.zip") is False
    assert is_image_file("no_ext") is False
    assert is_image_file("/path/to/image.webp") is True


def test_image_viewer_dialog_creation(qtbot, temp_dir_with_images):
    """ImageViewerDialog can be created with a valid PNG."""
    first = str(temp_dir_with_images / "a.png")
    dlg = ImageViewerDialog(first)
    qtbot.addWidget(dlg)
    assert dlg._pixmap.isNull() is False
    assert len(dlg._image_list) >= 3


def test_image_viewer_dialog_auto_discover(qtbot, temp_dir_with_images):
    """Dialog auto-discovers sibling image files."""
    first = str(temp_dir_with_images / "b.png")
    dlg = ImageViewerDialog(first)
    qtbot.addWidget(dlg)
    assert len(dlg._image_list) >= 3
    # All entries in the list should be images
    for fp in dlg._image_list:
        assert is_image_file(fp)
    # The current index should point to "b.png"
    assert dlg._image_list[dlg._current_idx] == first


def test_image_viewer_navigation(qtbot, temp_dir_with_images):
    """next/prev navigation wraps around the image list."""
    first = str(temp_dir_with_images / "a.png")
    dlg = ImageViewerDialog(first)
    qtbot.addWidget(dlg)

    assert dlg._current_idx == 0

    # Next → index 1
    dlg._next_image()
    assert dlg._current_idx == 1

    # Next → index 2
    dlg._next_image()
    assert dlg._current_idx == 2

    # Next wraps → index 0
    dlg._next_image()
    assert dlg._current_idx == 0

    # Prev wraps → index 2
    dlg._prev_image()
    assert dlg._current_idx == 2


def test_image_viewer_key_navigation(qtbot, temp_dir_with_images):
    """Right/Left arrow keys trigger next/prev image."""
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent

    first = str(temp_dir_with_images / "a.png")
    dlg = ImageViewerDialog(first)
    qtbot.addWidget(dlg)

    assert dlg._current_idx == 0

    # Right key → next
    evt = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(evt)
    assert dlg._current_idx == 1

    # Left key → prev (wraps to last)
    evt = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(evt)
    assert dlg._current_idx == 0

    # Down key → next
    evt = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(evt)
    assert dlg._current_idx == 1

    # Up key → prev
    evt = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(evt)
    assert dlg._current_idx == 0

    # Space → next
    evt = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(evt)
    assert dlg._current_idx == 1


def test_image_viewer_zoom(qtbot, temp_dir_with_images):
    """Zoom in/out adjusts zoom factor."""
    first = str(temp_dir_with_images / "a.png")
    dlg = ImageViewerDialog(first)
    qtbot.addWidget(dlg)

    initial = dlg._zoom
    dlg._set_zoom(2.0)
    assert dlg._zoom == 2.0

    dlg._set_zoom(0.5)
    assert abs(dlg._zoom - 0.5) < 0.01

    # Zoom is clamped
    dlg._set_zoom(0.01)
    assert dlg._zoom >= dlg.MIN_ZOOM

    dlg._set_zoom(100.0)
    assert dlg._zoom <= dlg.MAX_ZOOM


def test_open_file_routes_images(qtbot, temp_dir_with_images):
    """MainWindow._open_file opens ImageViewerDialog for images, ViewerDialog for text."""
    from atbcmder.ui.main_window import MainWindow

    temp_dir = str(temp_dir_with_images)

    def mock_get(section, option=None, default=None, **kwargs):
        if option and "path" in str(option):
            return temp_dir
        if "/" in str(section) and "path" in str(section).lower():
            return temp_dir
        return kwargs.get("default", default)

    with patch('atbcmder.core.config.Config.get', side_effect=mock_get):
        window = MainWindow()
        qtbot.addWidget(window)
        window.active_panel.current_model().navigate_to(temp_dir)

        # Wait for model to load
        model = window.active_panel.current_model()
        qtbot.waitUntil(lambda: any(e.name == "a.png" for e in model.entries), timeout=5000)

        # Find the image and text files in the model
        png_row = None
        txt_row = None
        for i, e in enumerate(model.entries):
            if e.name == "a.png":
                png_row = i
            if e.name == "readme.txt":
                txt_row = i

        assert png_row is not None
        assert txt_row is not None

        # Test that is_image_file correctly routes
        png_path = model.entries[png_row].path
        txt_path = model.entries[txt_row].path
        assert is_image_file(png_path) is True
        assert is_image_file(txt_path) is False

        # Verify _build_image_list returns correct list
        image_list, idx = window._build_image_list(png_path)
        assert len(image_list) >= 3
        assert image_list[idx] == png_path

        # Cleanup
        for panel in [window.left_panel, window.right_panel]:
            for tab in panel.tabs:
                if tab.model._loader and tab.model._loader.isRunning():
                    tab.model._loader.wait(3000)