"""Tests for EditorStatusBar in ui/editor."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.editor.status_bar import EditorStatusBar


def test_editor_status_bar_updates_and_dirty(qtbot):
    bar = EditorStatusBar()
    qtbot.addWidget(bar)
    bar.show()

    # Initial state
    assert bar.dirty_label.isVisible() is False

    # Position update with total lines
    bar.update_position(10, 5, 50)
    assert "10" in bar.pos_label.text()
    assert "5" in bar.pos_label.text()
    assert "50" in bar.pos_label.text()

    # Position update without total lines
    bar.update_position(42, 7, 0)
    assert "42" in bar.pos_label.text()
    assert "7" in bar.pos_label.text()

    # Clamping negative coordinates
    bar.update_position(-1, -1, -5)
    assert "1" in bar.pos_label.text()

    # Dirty status
    bar.set_dirty(True)
    assert bar.is_dirty is True
    assert bar.dirty_label.isVisible() is True
    assert "Modified" in bar.dirty_label.text() or "已修改" in bar.dirty_label.text()

    bar.set_dirty(False)
    assert bar.is_dirty is False
    assert bar.dirty_label.isVisible() is False

    # EOL format
    bar.update_eol_format("LF")
    assert bar.eol_btn.text() == "LF ▾"
    assert bar.eol_format == "LF"

    # File size
    bar.update_file_size(2048)
    assert "2.0 KB" in bar.size_label.text() or "2 KB" in bar.size_label.text()


def test_editor_status_bar_selection(qtbot):
    bar = EditorStatusBar()
    qtbot.addWidget(bar)

    # Empty selection
    bar.update_selection(0, 0)
    assert bar.sel_label.text() == ""

    # Character-only selection
    bar.update_selection(25, 0)
    assert "25" in bar.sel_label.text()

    # Selection with byte count
    bar.update_selection(100, 200)
    assert "100" in bar.sel_label.text()
    assert "200" in bar.sel_label.text() or "B" in bar.sel_label.text()


def test_editor_status_bar_eol_menu_and_signals(qtbot):
    bar = EditorStatusBar()
    qtbot.addWidget(bar)

    menu = bar.eol_menu
    assert menu is not None

    actions = {a.text(): a for a in menu.actions() if not a.isSeparator()}
    assert any("CRLF" in text for text in actions)
    assert any("LF" in text for text in actions)

    # Find CRLF action and trigger
    crlf_action = next(a for text, a in actions.items() if "CRLF" in text)
    with qtbot.waitSignal(bar.eol_format_changed) as blocker:
        crlf_action.trigger()

    assert blocker.args == ["CRLF"]
    assert bar.eol_btn.text() == "CRLF ▾"
    assert bar.eol_format == "CRLF"

    # Find LF action and trigger
    lf_action = next(a for text, a in actions.items() if "LF" in text and "CRLF" not in text)
    with qtbot.waitSignal(bar.eol_format_changed) as blocker:
        lf_action.trigger()

    assert blocker.args == ["LF"]
    assert bar.eol_btn.text() == "LF ▾"
    assert bar.eol_format == "LF"


def test_editor_status_bar_encoding_menus_and_signals(qtbot):
    bar = EditorStatusBar()
    qtbot.addWidget(bar)

    assert "UTF-8" in bar.encoding_btn.text()
    assert bar.current_encoding == "UTF-8"

    # Verify reload encoding submenu and signal
    reload_menu = bar.reload_encoding_menu
    assert reload_menu is not None

    reload_actions = [a for a in reload_menu.actions() if not a.isSeparator()]
    gb18030_reload = next(a for a in reload_actions if "GB18030" in a.text())

    with qtbot.waitSignal(bar.reload_encoding_changed) as blocker:
        gb18030_reload.trigger()

    assert blocker.args == ["GB18030"]
    # The label only changes once the window has reloaded successfully (#232)
    assert bar.encoding_btn.text() == "UTF-8 ▾"
    assert bar.current_encoding == "UTF-8"

    # Verify save encoding submenu and signal
    save_menu = bar.save_encoding_menu
    assert save_menu is not None

    save_actions = [a for a in save_menu.actions() if not a.isSeparator()]
    utf16_save = next(a for a in save_actions if "UTF-16 LE" in a.text())

    with qtbot.waitSignal(bar.save_encoding_changed) as blocker:
        utf16_save.trigger()

    assert blocker.args == ["UTF-16 LE"]
    assert bar.encoding_btn.text() == "UTF-16 LE ▾"
    assert bar.current_encoding == "UTF-16 LE"

    # Direct encoding update
    bar.update_encoding("Big5")
    assert bar.encoding_btn.text() == "Big5 ▾"
    assert bar.current_encoding == "Big5"


def test_editor_status_bar_retranslate(qtbot):
    bar = EditorStatusBar()
    qtbot.addWidget(bar)
    bar.show()

    bar.set_dirty(True)
    bar.retranslate_ui()
    assert bar.pos_label.text() != ""
    assert bar.dirty_label.isVisible() is True
    assert bar.pos_label.toolTip() != ""
