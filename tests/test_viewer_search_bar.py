"""Tests for ViewerSearchBar in universal_viewer."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.search_bar import ViewerSearchBar


def test_viewer_search_bar_signals(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)

    with qtbot.waitSignal(bar.search_text_changed) as blocker:
        bar.search_input.setText("keyword")
    assert blocker.args == ["keyword"]
    assert bar.search_text == "keyword"

    bar.set_match_info(3, 10)
    assert bar.match_label.text() == "3/10"

    bar.set_match_info(0, 0)
    assert bar.match_label.text() == "0/0"


def test_viewer_search_bar_options_signals(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)

    assert bar.case_sensitive is False
    assert bar.whole_word is False
    assert bar.is_regex is False

    # Toggle Case Sensitive
    with qtbot.waitSignal(bar.options_changed) as blocker:
        bar.case_checkbox.setChecked(True)
    assert blocker.args == [True, False, False]
    assert bar.case_sensitive is True

    # Toggle Whole Word
    with qtbot.waitSignal(bar.options_changed) as blocker:
        bar.whole_word_checkbox.setChecked(True)
    assert blocker.args == [True, True, False]
    assert bar.whole_word is True

    # Toggle Regex
    with qtbot.waitSignal(bar.options_changed) as blocker:
        bar.regex_checkbox.setChecked(True)
    assert blocker.args == [True, True, True]
    assert bar.is_regex is True

    # Property setters
    bar.case_sensitive = False
    assert bar.case_checkbox.isChecked() is False
    bar.whole_word = False
    assert bar.whole_word_checkbox.isChecked() is False
    bar.is_regex = False
    assert bar.regex_checkbox.isChecked() is False


def test_viewer_search_bar_prev_next_signals(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)

    with qtbot.waitSignal(bar.find_next_requested):
        qtbot.mouseClick(bar.next_button, Qt.MouseButton.LeftButton)

    with qtbot.waitSignal(bar.find_prev_requested):
        qtbot.mouseClick(bar.prev_button, Qt.MouseButton.LeftButton)


def test_viewer_search_bar_return_and_shortcuts(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    bar.show()

    bar.search_input.setText("hello")

    # Enter -> find_next_requested
    with qtbot.waitSignal(bar.find_next_requested):
        qtbot.keyPress(bar.search_input, Qt.Key.Key_Return)

    # Shift+Enter -> find_prev_requested
    with qtbot.waitSignal(bar.find_prev_requested):
        qtbot.keyPress(bar.search_input, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)

    # F3 -> find_next_requested
    with qtbot.waitSignal(bar.find_next_requested):
        qtbot.keyPress(bar.search_input, Qt.Key.Key_F3)

    # Shift+F3 -> find_prev_requested
    with qtbot.waitSignal(bar.find_prev_requested):
        qtbot.keyPress(bar.search_input, Qt.Key.Key_F3, Qt.KeyboardModifier.ShiftModifier)


def test_viewer_search_bar_escape_closes(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    bar.show()
    assert bar.isVisible() is True

    # Escape from inside search_input emits closed and hides bar
    with qtbot.waitSignal(bar.closed):
        qtbot.keyPress(bar.search_input, Qt.Key.Key_Escape)

    assert bar.isVisible() is False

    # Show again, test close button
    bar.show()
    assert bar.isVisible() is True
    with qtbot.waitSignal(bar.closed):
        qtbot.mouseClick(bar.close_button, Qt.MouseButton.LeftButton)
    assert bar.isVisible() is False

    # Show again, test Escape on bar itself
    bar.show()
    assert bar.isVisible() is True
    with qtbot.waitSignal(bar.closed):
        qtbot.keyPress(bar, Qt.Key.Key_Escape)
    assert bar.isVisible() is False


def test_viewer_search_bar_show_and_focus_and_clear(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    bar.hide()

    bar.search_text = "test_text"
    bar.set_match_info(2, 5)
    assert bar.search_input.text() == "test_text"
    assert bar.match_label.text() == "2/5"

    bar.show_and_focus()
    assert bar.isVisible() is True
    assert bar.search_input.hasFocus() is True
    assert bar.search_input.selectedText() == "test_text"

    bar.clear_search()
    assert bar.search_input.text() == ""
    assert bar.match_label.text() == "0/0"
