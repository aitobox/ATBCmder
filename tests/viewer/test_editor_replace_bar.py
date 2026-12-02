"""
Tests for EditorReplaceBar in the code editor.
"""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent

from atbcmder.ui.editor.replace_bar import EditorReplaceBar


def test_editor_replace_bar_modes_and_signals(qtbot) -> None:
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)

    # Test Find mode
    bar.show_find()
    assert bar.isVisible() is True
    assert bar.replace_widget.isVisible() is False
    assert bar.is_replace_visible is False

    # Test Replace mode
    bar.show_replace()
    assert bar.isVisible() is True
    assert bar.replace_widget.isVisible() is True
    assert bar.is_replace_visible is True

    # Test replace signals
    bar.search_input.setText("old")
    bar.replace_input.setText("new")

    with qtbot.waitSignal(bar.replace_requested) as blocker:
        bar.replace_btn.click()
    assert blocker.args == ["old", "new"]

    with qtbot.waitSignal(bar.replace_all_requested) as blocker:
        bar.replace_all_btn.click()
    assert blocker.args == ["old", "new"]


def test_editor_replace_bar_properties_and_accessors(qtbot) -> None:
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)

    # Search & Replace text properties
    bar.search_text = "hello"
    assert bar.search_text == "hello"
    assert bar.search_input.text() == "hello"

    bar.replace_text = "world"
    assert bar.replace_text == "world"
    assert bar.replace_input.text() == "world"

    # Options properties
    assert bar.case_sensitive is False
    bar.case_sensitive = True
    assert bar.case_sensitive is True
    assert bar.case_checkbox.isChecked() is True

    assert bar.whole_word is False
    bar.whole_word = True
    assert bar.whole_word is True
    assert bar.whole_word_checkbox.isChecked() is True

    assert bar.is_regex is False
    bar.is_regex = True
    assert bar.is_regex is True
    assert bar.regex_checkbox.isChecked() is True


def test_editor_replace_bar_options_changed_signal(qtbot) -> None:
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)

    with qtbot.waitSignal(bar.options_changed) as blocker:
        bar.case_checkbox.setChecked(True)
    assert blocker.args == [True, False, False]

    with qtbot.waitSignal(bar.options_changed) as blocker:
        bar.whole_word_checkbox.setChecked(True)
    assert blocker.args == [True, True, False]

    with qtbot.waitSignal(bar.options_changed) as blocker:
        bar.regex_checkbox.setChecked(True)
    assert blocker.args == [True, True, True]


def test_editor_replace_bar_navigation_and_text_signals(qtbot) -> None:
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)

    # Search text changed signal
    with qtbot.waitSignal(bar.search_text_changed) as blocker:
        bar.search_input.setText("find_me")
    assert blocker.args == ["find_me"]

    # Replace text changed signal
    with qtbot.waitSignal(bar.replace_text_changed) as blocker:
        bar.replace_input.setText("replace_me")
    assert blocker.args == ["replace_me"]

    # Prev / Next button signals
    with qtbot.waitSignal(bar.find_next_requested):
        bar.next_btn.click()

    with qtbot.waitSignal(bar.find_prev_requested):
        bar.prev_btn.click()


def test_editor_replace_bar_match_info_and_clear(qtbot) -> None:
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)

    bar.set_match_info(3, 10)
    assert bar.match_label.text() == "3/10"

    bar.set_match_info(0, 0)
    assert bar.match_label.text() == "0/0"

    bar.set_match_info(0, 5)
    assert bar.match_label.text() == "0/0"

    bar.search_text = "test"
    bar.replace_text = "sample"
    bar.set_match_info(2, 4)
    bar.clear()
    assert bar.search_text == ""
    assert bar.replace_text == ""
    assert bar.match_label.text() == "0/0"


def test_editor_replace_bar_close(qtbot) -> None:
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)

    bar.show_find()
    assert bar.isVisible() is True

    with qtbot.waitSignal(bar.closed):
        bar.close_btn.click()
    assert bar.isVisible() is False


def test_editor_replace_bar_keyboard_shortcuts(qtbot) -> None:
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)
    bar.show_replace()

    # Enter on search_input -> find_next_requested
    with qtbot.waitSignal(bar.find_next_requested):
        qtbot.keyClick(bar.search_input, Qt.Key.Key_Return)

    # Shift+Enter on search_input -> find_prev_requested
    with qtbot.waitSignal(bar.find_prev_requested):
        qtbot.keyClick(bar.search_input, Qt.Key.Key_Return, modifier=Qt.KeyboardModifier.ShiftModifier)

    # F3 on search_input -> find_next_requested
    with qtbot.waitSignal(bar.find_next_requested):
        qtbot.keyClick(bar.search_input, Qt.Key.Key_F3)

    # Shift+F3 on search_input -> find_prev_requested
    with qtbot.waitSignal(bar.find_prev_requested):
        qtbot.keyClick(bar.search_input, Qt.Key.Key_F3, modifier=Qt.KeyboardModifier.ShiftModifier)

    # Enter on replace_input -> replace_requested
    bar.search_text = "pattern"
    bar.replace_text = "target"
    with qtbot.waitSignal(bar.replace_requested) as blocker:
        qtbot.keyClick(bar.replace_input, Qt.Key.Key_Return)
    assert blocker.args == ["pattern", "target"]

    # Escape on search_input -> closed
    with qtbot.waitSignal(bar.closed):
        qtbot.keyClick(bar.search_input, Qt.Key.Key_Escape)
    assert bar.isVisible() is False


def test_invalid_regex_is_reported_in_match_counter(qtbot) -> None:
    from atbcmder.ui.editor.window import EditorWindow
    win = EditorWindow("")
    qtbot.addWidget(win)
    win.code_editor.setPlainText("abc")
    win.replace_bar.is_regex = True
    win.replace_bar.search_text = "a(("
    win._update_search_matches(move_cursor=False)
    assert win.replace_bar.match_label.toolTip()  # the re.error message
    win.replace_bar.search_text = "a"
    win._update_search_matches(move_cursor=False)
    assert win.replace_bar.match_label.toolTip() == ""


def test_editor_replace_bar_debounce_and_in_selection(qtbot) -> None:
    from PySide6.QtTest import QTest

    bar = EditorReplaceBar()
    qtbot.addWidget(bar)
    bar.show_find()
    bar.debounce_ms = 80

    debounced: list[str] = []
    bar.search_query_debounced.connect(debounced.append)

    # Interactive typing debounces instead of emitting on every keystroke
    QTest.keyClicks(bar.search_input, "abc")
    assert debounced == []
    assert bar._search_debounce_timer.isActive() is True

    qtbot.waitUntil(lambda: debounced == ["abc"], timeout=1000)
    assert debounced == ["abc"]

    # Pressing Enter flushes pending debounced search immediately
    debounced.clear()
    QTest.keyClicks(bar.search_input, "d")
    assert debounced == []
    with qtbot.waitSignal(bar.find_next_requested):
        qtbot.keyClick(bar.search_input, Qt.Key.Key_Return)
    assert debounced == ["abcd"]

    # In Selection checkbox property and signal
    assert bar.in_selection is False
    with qtbot.waitSignal(bar.in_selection_changed) as blocker:
        bar.in_selection_checkbox.setChecked(True)
    assert blocker.args == [True]
    assert bar.in_selection is True
