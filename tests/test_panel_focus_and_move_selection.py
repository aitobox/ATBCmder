"""
Tests for panel focus highlight cancellation and move operation selection clearing.
"""
from __future__ import annotations

import os
import pytest
from PySide6.QtCore import Qt, QModelIndex, QRect
from PySide6.QtGui import QPainter, QImage, QColor
from PySide6.QtWidgets import QStyleOptionViewItem, QWidget

from atbcmder.core.fs_model import FileSystemModel, FileEntry
from atbcmder.ui.delegates import MacFileItemDelegate
from atbcmder.core.theme_manager import ThemeManager


def test_model_active_panel_state(qtbot, tmp_path):
    """Test that FileSystemModel supports _is_active_panel state and BackgroundRole reflects it."""
    # Create sample files
    (tmp_path / "file1.txt").write_text("hello")
    (tmp_path / "file2.txt").write_text("world")
    (tmp_path / "file3.txt").write_text("foo")

    ThemeManager.instance().apply("classic")
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 3, timeout=3000)

    sample_model = model
    sample_model.set_active_row(0)

    # Active panel is True by default
    sample_model.set_active_panel(True)
    idx0 = sample_model.index(0, 0)
    bg_active = sample_model.data(idx0, Qt.ItemDataRole.BackgroundRole)
    assert bg_active is not None
    assert bg_active == QColor("#EAEDED")

    # When active panel is False, unmarked active row should return None
    sample_model.set_active_panel(False)
    bg_inactive = sample_model.data(idx0, Qt.ItemDataRole.BackgroundRole)
    assert bg_inactive is None

    # Marked row should still return selected color even if inactive
    sample_model.toggle_selection(1)
    idx1 = sample_model.index(1, 0)
    bg_marked = sample_model.data(idx1, Qt.ItemDataRole.BackgroundRole)
    assert bg_marked is not None
    assert bg_marked == QColor("#D35400")


def test_delegate_unfocused_active_row_not_highlighted(qtbot, tmp_path):
    """Test that MacFileItemDelegate does not draw focus highlight when widget is not focused."""
    (tmp_path / "file1.txt").write_text("hello")
    (tmp_path / "file2.txt").write_text("world")

    ThemeManager.instance().apply("stylish")
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=3000)

    sample_model = model
    sample_model.set_active_row(0)
    sample_model.toggle_selection(1)

    widget = QWidget()
    qtbot.addWidget(widget)
    widget.clearFocus()
    assert not widget.hasFocus()

    delegate = MacFileItemDelegate(widget)

    # 1. Unfocused unmarked active row (index 0)
    option0 = QStyleOptionViewItem()
    option0.widget = widget
    option0.rect = QRect(0, 0, 200, 24)

    image0 = QImage(200, 24, QImage.Format.Format_ARGB32)
    image0.fill(Qt.GlobalColor.white)
    painter0 = QPainter(image0)

    idx0 = sample_model.index(0, 0)
    delegate.paint(painter0, option0, idx0)
    painter0.end()

    # The background should stay un-highlighted because active row is not highlighted when unfocused.
    # We check that the color is NOT the typical active-selection blue (hue ~210-220, saturation > 20%)
    # rather than asserting exact white, because macOS rendering may apply subtle system tints.
    pixel0 = image0.pixelColor(100, 12)
    r, g, b = pixel0.red(), pixel0.green(), pixel0.blue()
    # Not a strong blue highlight (active selection would have b >> r, b >> g significantly)
    is_selection_blue = (b > r + 30) and (b > g + 10) and (b > 180)
    assert not is_selection_blue, (
        f"Unfocused active row should not show selection-blue highlight, got {pixel0.name()}"
    )

    # 2. Unfocused marked row (index 1)
    option1 = QStyleOptionViewItem()
    option1.widget = widget
    option1.rect = QRect(0, 0, 200, 24)

    image1 = QImage(200, 24, QImage.Format.Format_ARGB32)
    image1.fill(Qt.GlobalColor.white)
    painter1 = QPainter(image1)

    idx1 = sample_model.index(1, 0)
    delegate.paint(painter1, option1, idx1)
    painter1.end()

    # Marked row should have soft blue background (approx #D6E8FD or similar light blue).
    # Allow ~6% tolerance per channel to accommodate platform rendering variation.
    pixel1 = image1.pixelColor(100, 12)
    r1, g1, b1 = pixel1.red(), pixel1.green(), pixel1.blue()
    if ThemeManager.instance().is_dark():
        assert b1 > g1 > r1 and b1 > 50, (
            f"Marked row should show soft blue selection highlight in dark mode, got {pixel1.name()}"
        )
    else:
        assert b1 > g1 > r1 and b1 > 200 and r1 > 180, (
            f"Marked row should show soft blue selection highlight, got {pixel1.name()}"
        )


def test_view_focus_events(qtbot, tmp_path):
    """Test that FileTableView and ThumbnailView update model active panel state on focus in/out."""
    from atbcmder.ui.file_panel import FileTableView
    from atbcmder.ui.thumbnail_view import ThumbnailView
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtCore import QEvent

    (tmp_path / "file1.txt").write_text("hello")
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 1, timeout=3000)

    view = FileTableView(model)
    qtbot.addWidget(view)

    # Trigger focusInEvent
    view.focusInEvent(QFocusEvent(QEvent.Type.FocusIn))
    assert model._is_active_panel is True

    # Trigger focusOutEvent
    view.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
    assert model._is_active_panel is False

    # Also test ThumbnailView
    thumb_view = ThumbnailView(model)
    qtbot.addWidget(thumb_view)
    thumb_view.focusInEvent(QFocusEvent(QEvent.Type.FocusIn))
    assert model._is_active_panel is True
    thumb_view.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
    assert model._is_active_panel is False


def test_deselect_all_clears_history(qtbot, tmp_path):
    """Test that deselect_all clears _selected and navigation history selection."""
    (tmp_path / "file1.txt").write_text("hello")
    (tmp_path / "file2.txt").write_text("world")
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=3000)

    model.select_all()
    assert len(model._selected) >= 2

    model.deselect_all()
    assert len(model._selected) == 0
    assert len(model._nav_history.get_selection(str(tmp_path))) == 0


def test_move_operation_clears_source_selection(qtbot, tmp_path, monkeypatch):
    """Test that MainWindow._on_operation_finished clears selection on source panel when operation is a move."""
    from atbcmder.ui.main_window import MainWindow
    from PySide6.QtCore import QObject

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    dst_dir = tmp_path / "dst"
    dst_dir.mkdir()

    (src_dir / "file1.txt").write_text("1")
    (src_dir / "file2.txt").write_text("2")

    win = MainWindow()
    qtbot.addWidget(win)
    win.left_panel.current_model().navigate_to(str(src_dir))
    win.right_panel.current_model().navigate_to(str(dst_dir))

    qtbot.waitUntil(lambda: win.left_panel.current_model().rowCount() >= 2, timeout=3000)

    left_model = win.left_panel.current_model()
    left_model.select_all()
    assert len(left_model._selected) >= 2

    # Simulate a move worker finishing
    class DummyMoveWorker(QObject):
        def __init__(self):
            super().__init__()
            self.is_move = True
            self.sources = [str(src_dir / "file1.txt"), str(src_dir / "file2.txt")]

    dummy_worker = DummyMoveWorker()
    monkeypatch.setattr(win, "sender", lambda: dummy_worker)

    win._on_operation_finished(success=True, message="")

    # Verify that left panel selection is completely cleared
    assert len(left_model._selected) == 0
    assert len(left_model._nav_history.get_selection(str(src_dir))) == 0


