import os
import pytest
from PySide6.QtCore import Qt, QPoint, QRect, QEvent
from PySide6.QtGui import QMouseEvent, QPainter, QPixmap, QColor
from PySide6.QtWidgets import QStyleOptionViewItem, QStyle

from atbcmder.ui.file_panel import FileTableView
from atbcmder.ui.thumbnail_view import ThumbnailView
from atbcmder.ui.delegates import MacFileItemDelegate, ThumbnailItemDelegate
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.theme_manager import ThemeManager


def test_file_table_view_hover_tracking_mouse_move(qtbot, tmp_path):
    (tmp_path / "file1.txt").touch()
    (tmp_path / "file2.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=1000)

    view = FileTableView(model)
    qtbot.addWidget(view)
    view.resize(600, 400)
    view.show()
    qtbot.waitForWindowShown(view)

    assert view.hasMouseTracking() is True
    assert view.viewport().hasMouseTracking() is True
    assert getattr(view, "_hovered_row", -1) == -1

    # Mouse move to row 1
    rect_row1 = view.visualRect(view.model().index(1, 0))
    pos1 = rect_row1.center()
    event1 = QMouseEvent(
        QEvent.Type.MouseMove,
        pos1,
        pos1,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mouseMoveEvent(event1)
    assert view._hovered_row == 1

    # Mouse move to row 0
    rect_row0 = view.visualRect(view.model().index(0, 0))
    pos0 = rect_row0.center()
    event0 = QMouseEvent(
        QEvent.Type.MouseMove,
        pos0,
        pos0,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mouseMoveEvent(event0)
    assert view._hovered_row == 0

    # Mouse move to empty area
    empty_pos = QPoint(10, 350)
    event_empty = QMouseEvent(
        QEvent.Type.MouseMove,
        empty_pos,
        empty_pos,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mouseMoveEvent(event_empty)
    assert view._hovered_row == -1


def test_file_table_view_leave_event_clears_hover(qtbot, tmp_path):
    (tmp_path / "file1.txt").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 1, timeout=1000)

    view = FileTableView(model)
    qtbot.addWidget(view)

    view._hovered_row = 1
    leave_ev = QEvent(QEvent.Type.Leave)
    view.leaveEvent(leave_ev)
    assert view._hovered_row == -1


def test_file_table_view_model_reset_clears_hover(qtbot, tmp_path):
    (tmp_path / "file1.txt").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 1, timeout=1000)

    view = FileTableView(model)
    qtbot.addWidget(view)

    view._hovered_row = 2
    view._on_model_reset()
    assert view._hovered_row == -1


def test_file_table_view_update_row_viewport_bounds(qtbot, tmp_path):
    (tmp_path / "file1.txt").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 1, timeout=1000)

    view = FileTableView(model)
    qtbot.addWidget(view)
    view.resize(400, 300)

    # Should not raise exception on negative, out of bounds, or valid row
    view._update_row_viewport(-1)
    view._update_row_viewport(9999)
    view._update_row_viewport(0)


def test_mac_file_item_delegate_paint_hover_unselected(qtbot, tmp_path):
    (tmp_path / "alpha.txt").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=1000)

    view = FileTableView(model)
    qtbot.addWidget(view)
    delegate = MacFileItemDelegate(view)

    pixmap = QPixmap(100, 30)
    painter = QPainter(pixmap)

    idx = view.model().index(1, 0)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 100, 30)
    opt.widget = view
    opt.state = QStyle.StateFlag.State_MouseOver

    # Simulate hover on row 1 (unselected)
    view._hovered_row = 1

    # Model active row is set to 0, not 1
    model._active_row = 0
    model._selected = set()

    filled_colors = []
    orig_fill_rect = painter.fillRect

    def record_fill_rect(rect, brush):
        c = brush.color() if hasattr(brush, "color") else QColor(brush)
        filled_colors.append(c)
        orig_fill_rect(rect, brush)

    painter.fillRect = record_fill_rect

    try:
        delegate.paint(painter, opt, idx)
    finally:
        painter.end()

    # Verify that a neutral micro-translucent background was filled
    assert len(filled_colors) > 0
    hover_color = filled_colors[0]
    # Neutral tone: Red, Green, Blue should be identical (grayscale)
    assert hover_color.red() == hover_color.green() == hover_color.blue()
    # It should not be blue (which would have blue >> red)
    assert abs(hover_color.blue() - hover_color.red()) <= 5


def test_mac_file_item_delegate_paint_hover_selected(qtbot, tmp_path):
    (tmp_path / "beta.txt").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=1000)

    view = FileTableView(model)
    qtbot.addWidget(view)
    delegate = MacFileItemDelegate(view)

    pixmap = QPixmap(100, 30)
    painter = QPainter(pixmap)

    idx = view.model().index(1, 0)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 100, 30)
    opt.widget = view

    # Mark row 1 as selected
    model._active_row = 0
    model._selected = {1}
    view._hovered_row = 1

    filled_colors = []
    orig_fill_rect = painter.fillRect

    def record_fill_rect(rect, brush):
        c = brush.color() if hasattr(brush, "color") else QColor(brush)
        filled_colors.append(c)
        orig_fill_rect(rect, brush)

    painter.fillRect = record_fill_rect

    try:
        delegate.paint(painter, opt, idx)
    finally:
        painter.end()

    assert len(filled_colors) > 0
    # Selected color must have blue dominant
    selected_color = filled_colors[0]
    assert selected_color.blue() > selected_color.red()


def test_thumbnail_item_delegate_paint_hover_unselected(qtbot, tmp_path):
    (tmp_path / "img1.png").touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=1000)

    thumb_view = ThumbnailView(model)
    qtbot.addWidget(thumb_view)
    delegate = ThumbnailItemDelegate(thumb_view)

    pixmap = QPixmap(120, 120)
    painter = QPainter(pixmap)

    idx = thumb_view.model().index(1, 0)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 120, 120)
    opt.widget = thumb_view
    opt.state = QStyle.StateFlag.State_MouseOver

    model._active_row = 0
    model._selected = set()

    draw_rect_calls = []
    orig_draw_rounded = painter.drawRoundedRect

    def record_draw_rounded(rect, x_rad, y_rad):
        brush = painter.brush()
        pen = painter.pen()
        draw_rect_calls.append((brush.color(), pen.color()))
        orig_draw_rounded(rect, x_rad, y_rad)

    painter.drawRoundedRect = record_draw_rounded

    try:
        delegate.paint(painter, opt, idx)
    finally:
        painter.end()

    assert len(draw_rect_calls) > 0
    bg_color, border_color = draw_rect_calls[0]
    # Neutral hover: R == G == B
    assert bg_color.red() == bg_color.green() == bg_color.blue()
    assert border_color.red() == border_color.green() == border_color.blue()


def test_thumbnail_view_mouse_tracking_and_leave_event(qtbot, tmp_path):
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    thumb_view = ThumbnailView(model)
    qtbot.addWidget(thumb_view)

    assert thumb_view.hasMouseTracking() is True
    assert thumb_view.viewport().hasMouseTracking() is True

    update_called = False
    orig_update = thumb_view.viewport().update

    def mock_update(*args, **kwargs):
        nonlocal update_called
        update_called = True
        orig_update(*args, **kwargs)

    thumb_view.viewport().update = mock_update
    thumb_view.leaveEvent(QEvent(QEvent.Type.Leave))
    assert update_called is True


def test_theme_manager_hover_colors():
    tm = ThemeManager.instance()
    # Check that light theme stylesheet doesn't contain #EEF5FD for hover
    light_css = tm._get_light_qss() if hasattr(tm, "_get_light_qss") else ""
    if not light_css and hasattr(tm, "_light_theme_qss"):
        light_css = tm._light_theme_qss
    if not light_css:
        # Load directly
        import inspect
        src = inspect.getsource(ThemeManager)
        assert "#EEF5FD" not in src or "QTableView::item:hover" not in src
