"""Tests for CodeViewerWidget in universal_viewer."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QWheelEvent, QKeyEvent, QPaintEvent
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget


def test_code_viewer_widget_init_and_line_numbers(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.setPlainText("Line 1\nLine 2\nLine 3\nLine 4\nLine 5")

    assert widget.line_numbers_visible is True
    assert widget.line_number_area_width() > 0

    widget.toggle_line_numbers(False)
    assert widget.line_numbers_visible is False
    assert widget.line_number_area_width() == 0

    widget.toggle_line_numbers(True)
    assert widget.line_numbers_visible is True
    assert widget.line_number_area_width() > 0


def test_code_viewer_word_wrap_and_zoom(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)

    # Test wrap toggle
    widget.toggle_word_wrap(True)
    assert widget.is_word_wrap_enabled is True
    widget.toggle_word_wrap(False)
    assert widget.is_word_wrap_enabled is False

    # Test zoom
    initial_size = widget.font().pointSize()
    widget.zoom_in()
    assert widget.font().pointSize() == initial_size + 1
    widget.zoom_out()
    assert widget.font().pointSize() == initial_size
    widget.zoom_reset()
    assert widget.font().pointSize() == widget._default_font_size


def test_code_viewer_goto_line(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.setPlainText("Line 1\nLine 2\nLine 3")

    success = widget.goto_line(2)
    assert success is True
    assert widget.textCursor().blockNumber() == 1

    invalid_high = widget.goto_line(999)
    assert invalid_high is False

    invalid_low = widget.goto_line(0)
    assert invalid_low is False

    invalid_negative = widget.goto_line(-5)
    assert invalid_negative is False

    # Valid boundary lines
    assert widget.goto_line(1) is True
    assert widget.textCursor().blockNumber() == 0
    assert widget.goto_line(3) is True
    assert widget.textCursor().blockNumber() == 2


def test_code_viewer_zoom_limits(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)

    # Zoom out many times should clamp to minimum (e.g. 6)
    for _ in range(20):
        widget.zoom_out()
    assert widget.font().pointSize() >= 6

    # Zoom in many times should clamp to maximum (e.g. 72)
    for _ in range(100):
        widget.zoom_in()
    assert widget.font().pointSize() <= 72

    widget.zoom_reset()
    assert widget.font().pointSize() == widget._default_font_size


def test_code_viewer_wheel_zoom(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.show()

    initial_size = widget.font_point_size

    # Wheel up with Ctrl -> zoom in
    wheel_up = QWheelEvent(
        QPoint(10, 10),
        widget.mapToGlobal(QPoint(10, 10)),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False
    )
    widget.wheelEvent(wheel_up)
    assert widget.font_point_size == initial_size + 1

    # Wheel down with Ctrl -> zoom out
    wheel_down = QWheelEvent(
        QPoint(10, 10),
        widget.mapToGlobal(QPoint(10, 10)),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False
    )
    widget.wheelEvent(wheel_down)
    assert widget.font_point_size == initial_size


def test_code_viewer_current_line_highlight(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.setPlainText("Line 1\nLine 2\nLine 3")
    widget.highlight_current_line()
    selections = widget.extraSelections()
    assert len(selections) >= 1


def test_code_viewer_key_shortcuts_zoom(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.show()

    initial_size = widget.font_point_size

    # Ctrl+= (zoom in)
    event_in = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Equal,
        Qt.KeyboardModifier.ControlModifier,
        "="
    )
    widget.keyPressEvent(event_in)
    assert widget.font_point_size == initial_size + 1

    # Ctrl+- (zoom out)
    event_out = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Minus,
        Qt.KeyboardModifier.ControlModifier,
        "-"
    )
    widget.keyPressEvent(event_out)
    assert widget.font_point_size == initial_size

    # Ctrl+0 (zoom reset)
    widget.zoom_in()
    widget.zoom_in()
    event_reset = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_0,
        Qt.KeyboardModifier.ControlModifier,
        "0"
    )
    widget.keyPressEvent(event_reset)
    assert widget.font().pointSize() == widget._default_font_size


def test_code_viewer_line_number_paint(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.setPlainText("First line\nSecond line\nThird line")
    widget.resize(400, 300)
    widget.show()

    # Ensure paint event executes without error
    widget._line_number_area.repaint()
    assert widget.line_number_area_width() > 0


def test_code_viewer_caret_visibility_and_toggle(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)

    # By default, caret must be visible (1px) and keyboard selectable
    assert widget.cursorWidth() == 1
    assert widget.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByKeyboard

    # Toggle caret off
    widget.toggle_caret(False)
    assert widget.cursorWidth() == 0
    assert not (widget.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByKeyboard)

    # Toggle caret back on
    widget.toggle_caret(True)
    assert widget.cursorWidth() == 1
    assert widget.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByKeyboard


