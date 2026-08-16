"""Tests for ViewerStatusBar in universal_viewer."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMenu

from atbcmder.ui.universal_viewer import ViewerStatusBar


def test_viewer_status_bar_updates(qtbot):
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)

    bar.update_position(15, 3, 100)
    assert "15" in bar.pos_label.text()
    assert "3" in bar.pos_label.text()

    bar.update_encoding("GB18030")
    assert bar.encoding_btn.text() == "GB18030 ▾"

    bar.update_eol_format("CRLF")
    assert bar.eol_label.text() == "CRLF"

    bar.set_tail_status(True)
    assert bar.tail_label.text() != ""


def test_viewer_status_bar_position_and_selection(qtbot):
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)

    # Position with total lines
    bar.update_position(1, 1, 50)
    assert "1" in bar.pos_label.text()
    assert "50" in bar.pos_label.text()

    # Position without total lines (0 or negative)
    bar.update_position(42, 10, 0)
    assert "42" in bar.pos_label.text()
    assert "10" in bar.pos_label.text()

    # Negative coordinates clamped to 1
    bar.update_position(-5, -2, -10)
    assert "1" in bar.pos_label.text()

    # Selection with 0 count
    bar.update_selection(0, 0)
    assert bar.sel_label.text() == ""

    # Selection with only char_count
    bar.update_selection(50, 0)
    assert "50" in bar.sel_label.text()
    assert "B" not in bar.sel_label.text()

    # Selection with non-zero count
    bar.update_selection(120, 240)
    assert "120" in bar.sel_label.text()
    assert "240" in bar.sel_label.text()


def test_viewer_status_bar_file_info(qtbot):
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)

    # Small size
    bar.update_file_info(512, 100.0)
    assert "512" in bar.size_label.text()
    assert "100%" in bar.size_label.text()

    # MB size with progress
    bar.update_file_info(5 * 1024 * 1024, 45.5)
    assert "MB" in bar.size_label.text()
    assert "45.5%" in bar.size_label.text() or "46%" in bar.size_label.text() or "45%" in bar.size_label.text()

    # GB size
    bar.update_file_info(2 * 1024 * 1024 * 1024, 10.0)
    assert "GB" in bar.size_label.text()

    # Progress < 0 (no percentage)
    bar.update_file_info(1024, -1.0)
    assert "KB" in bar.size_label.text()
    assert "%" not in bar.size_label.text()


def test_viewer_status_bar_tail_status(qtbot):
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)
    bar.show()

    # Initial state
    assert bar.tail_label.text() == ""

    # Activate tail
    bar.set_tail_status(True)
    assert bar.tail_label.text() != ""
    assert bar.tail_label.isVisible()

    # Deactivate tail
    bar.set_tail_status(False)
    assert bar.tail_label.text() == ""


def test_viewer_status_bar_encoding_menu_and_signal(qtbot):
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)

    # Default encoding text
    assert "UTF-8" in bar.encoding_btn.text()
    assert bar.current_encoding == "UTF-8"

    # Check menu actions exist
    menu = bar.encoding_menu
    assert menu is not None
    action_encs = [a.data() or a.text() for a in menu.actions() if not a.isSeparator()]
    for enc in ["UTF-8", "GB18030", "GBK", "Big5", "Shift-JIS", "EUC-JP", "EUC-KR",
                "Windows-1252", "ISO-8859-1", "ASCII", "UTF-16 LE", "UTF-16 BE", "Auto-detect"]:
        assert enc in action_encs

    # Trigger action in menu -> signal emitted
    target_action = next(a for a in menu.actions() if (a.data() or a.text()) == "Shift-JIS")
    with qtbot.waitSignal(bar.encoding_changed) as blocker:
        target_action.trigger()
    assert blocker.args == ["Shift-JIS"]
    assert bar.encoding_btn.text() == "Shift-JIS ▾"
    assert bar.current_encoding == "Shift-JIS"

    # Custom encoding update
    bar.update_encoding("ISO-8859-15")
    assert bar.encoding_btn.text() == "ISO-8859-15 ▾"
    assert bar.current_encoding == "ISO-8859-15"


def test_viewer_status_bar_retranslate(qtbot):
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)

    bar.retranslate_ui()
    # Ensure no crash and labels retain sane values
    assert bar.pos_label.text() != ""
