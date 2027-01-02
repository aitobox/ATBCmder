"""Tests for ViewerSearchBar in universal_viewer."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.search_bar import ViewerSearchBar
from tests.viewer._loading import wait_loaded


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
    bar.activateWindow()
    assert bar.isVisible() is True
    assert bar.search_input.text() == "test_text"

    bar.clear_search()
    assert bar.search_input.text() == ""
    assert bar.match_label.text() == "0/0"


# ---------------------------------------------------------------------------
# Options visibility, feedback states and find-again keys
# ---------------------------------------------------------------------------

def test_search_bar_hides_and_resets_unsupported_options(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    bar.case_sensitive = True
    bar.set_options_visible(False)
    assert not bar.options_visible
    assert bar.case_checkbox.isHidden()
    assert not bar.case_sensitive  # A hidden option never silently filters results.
    bar.set_options_visible(True)
    assert bar.options_visible


def test_search_bar_zero_matches_turn_red(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    bar.search_text = "nothing"
    bar.set_match_info(0, 0)
    assert bar.has_no_match
    assert "FF3B30" in bar.search_input.styleSheet()
    assert bar.search_input.toolTip()

    bar.set_match_info(1, 3)
    assert not bar.has_no_match
    assert bar.search_input.styleSheet() == ""

    # An empty query is not a failed search.
    bar.search_text = ""
    bar.set_match_info(0, 0)
    assert not bar.has_no_match


def test_search_bar_regex_error_indicator(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    bar.search_text = "("
    bar.set_regex_error("missing ), unterminated subpattern")
    assert bar.regex_error
    assert bar.match_label.text() == "!"
    assert "unterminated" in bar.search_input.toolTip()
    bar.set_match_info(0, 0)
    assert bar.regex_error == ""


def test_search_bar_cmd_g_finds_again(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    bar.show_and_focus()
    with qtbot.waitSignal(bar.find_next_requested, timeout=500):
        QTest.keyClick(bar.search_input, Qt.Key.Key_G, Qt.KeyboardModifier.ControlModifier)
    with qtbot.waitSignal(bar.find_prev_requested, timeout=500):
        QTest.keyClick(bar.search_input, Qt.Key.Key_G,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)


def test_search_bar_uses_icon_buttons(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    for button in (bar.prev_button, bar.next_button, bar.close_button):
        assert button.text() == ""
        assert not button.icon().isNull()
        assert button.accessibleName()


# ---------------------------------------------------------------------------
# Counted find in panels
# ---------------------------------------------------------------------------

def test_document_search_counts_highlights_and_wraps(qtbot):
    from PySide6.QtWidgets import QTextBrowser
    from atbcmder.ui.universal_viewer.document_search import DocumentSearch

    bar = ViewerSearchBar()
    browser = QTextBrowser()
    qtbot.addWidget(bar)
    qtbot.addWidget(browser)
    browser.setPlainText("Apple pie, apple tart, pineapple 🍎 apple")
    search = DocumentSearch(bar, lambda: browser)

    search.search("apple")
    assert search.match_count == 4
    assert bar.match_label.text() == "1/4"
    assert len(browser.extraSelections()) == 4

    bar.whole_word = True
    assert search.match_count == 3  # "pineapple" no longer matches
    bar.case_sensitive = True
    assert search.match_count == 2

    search.find_next()
    search.find_next()  # wraps back to the first
    assert bar.match_label.text() == "1/2"
    search.find_prev()
    assert bar.match_label.text() == "2/2"
    assert browser.textCursor().selectedText() == "apple"

    bar.close_search()
    assert browser.extraSelections() == []


def test_document_search_reports_regex_errors(qtbot):
    from PySide6.QtWidgets import QTextBrowser
    from atbcmder.ui.universal_viewer.document_search import DocumentSearch

    bar = ViewerSearchBar()
    browser = QTextBrowser()
    qtbot.addWidget(bar)
    qtbot.addWidget(browser)
    browser.setPlainText("abc")
    search = DocumentSearch(bar, lambda: browser)
    bar.is_regex = True
    search.search("(")
    assert search.match_count == 0
    assert bar.regex_error


def test_markdown_panel_find_counts_all_matches(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
    md = tmp_path / "a.md"
    md.write_text("# Title\n\nfoo bar foo\n\nfoo again\n")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(md))
    wait_loaded(panel)
    panel._find_text("foo")
    assert panel.search_bar.match_label.text() == "1/3"
    panel.find_next()  # search bar hidden: F3 is ignored
    assert panel.search_bar.match_label.text() == "1/3"
    panel.show_search_bar()
    panel.find_next()
    assert panel.search_bar.match_label.text() == "2/3"
    panel.cleanup()


def test_sqlite_panel_search_counts_and_honours_options(tmp_path, qtbot):
    import sqlite3
    from atbcmder.ui.universal_viewer.sqlite_panel import SqlitePanel
    db = tmp_path / "s.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (name TEXT)")
    conn.executemany("INSERT INTO t VALUES (?)", [("Alpha",), ("alpha",), ("beta",)])
    conn.commit()
    conn.close()
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(str(db))
    wait_loaded(panel)
    qtbot.waitUntil(lambda: panel.table_view.model() is not None
                    and panel.table_view.model().rowCount() == 3, timeout=3000)
    panel._find_text("alpha")
    assert panel.search_bar.match_label.text() == "1/2"
    panel._find_text("alpha")
    assert panel.search_bar.match_label.text() == "2/2"
    panel.search_bar.case_sensitive = True
    panel._find_text("alpha")
    assert panel.search_bar.match_label.text().endswith("/1")
    panel.cleanup()


def test_viewer_escape_clears_text_search_highlights(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    f = tmp_path / "a.txt"
    f.write_text("one two one")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    dlg.show()
    panel = dlg.stack.currentWidget()
    qtbot.waitUntil(lambda: "one" in panel.code_viewer.toPlainText(), timeout=3000)
    panel.show_search_bar()
    panel.search_bar.search_text = "one"
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/2", timeout=3000)
    dlg._handle_escape()
    assert not panel.search_bar.isVisible()
    assert not panel._search_matches
    dlg.close()


def test_viewer_cmd_g_steps_matches_while_searching(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    f = tmp_path / "a.md"
    f.write_text("x y x y x\n")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    dlg.show()
    wait_loaded(dlg)
    panel = dlg.stack.currentWidget()
    panel.show_search_bar()
    panel._find_text("x")
    assert panel.search_bar.match_label.text() == "1/3"
    dlg.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_G,
                                Qt.KeyboardModifier.ControlModifier))
    assert panel.search_bar.match_label.text() == "2/3"
    dlg.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_G,
                                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
    assert panel.search_bar.match_label.text() == "1/3"
    dlg.close()


def test_viewer_hides_options_for_panels_without_option_support(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    f = tmp_path / "a.csv"
    f.write_text("a,b\n1,2\n")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    panel = dlg.stack.currentWidget()
    bar = panel.get_search_widget()
    if bar is not None and hasattr(bar, "options_visible"):
        from atbcmder.ui.universal_viewer.base_panel import ViewerCapabilities
        assert bar.options_visible == panel.supports(ViewerCapabilities.SEARCH_OPTIONS)
    dlg.close()
