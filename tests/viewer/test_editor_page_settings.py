"""Tests for EditorPage settings saving and runtime application in CodeEditorWidget and EditorWindow."""
from __future__ import annotations

from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit
from unittest.mock import patch

import pytest

from atbcmder.core.config import Config
from atbcmder.ui.options.page_editor import EditorPage
from atbcmder.ui.editor.code_editor import CodeEditorWidget
from atbcmder.ui.editor.window import EditorWindow


@pytest.fixture(autouse=True)
def auto_discard_editor_changes():
    """Auto-answer 'Unsaved Changes' QMessageBox with Discard for every test."""
    with patch(
        "atbcmder.ui.editor.window.QMessageBox.warning",
        return_value=QMessageBox.StandardButton.Discard,
    ):
        yield



def test_editor_page_save_and_load(qtbot):
    """Test that EditorPage saves all 8 settings to Config and loads them properly."""
    cfg = Config()
    page = EditorPage()
    qtbot.addWidget(page)

    page._font_combo.setCurrentFont(QFont("Courier"))
    page._font_size_spin.setValue(18)
    page._tab_spin.setValue(6)
    page._edge_spin.setValue(100)
    page._indent_spin.setValue(4)
    page._wordwrap_check.setChecked(True)
    page._findcursor_check.setChecked(False)
    page._external_group.enabled_check.setChecked(True)
    page._external_group.path_edit.setText("/Applications/TextEdit.app")
    page._external_group.params_edit.setText("%f")

    page.save_settings()

    assert cfg.get("editor", "font_name") == page._font_combo.currentFont().family()
    assert cfg.get("editor", "font_size") == 18
    assert cfg.get("editor", "tab_width") == 6
    assert cfg.get("editor", "right_edge") == 100
    assert cfg.get("editor", "block_indent") == 4
    assert cfg.get("editor", "word_wrap") is True
    assert cfg.get("editor", "find_word_at_cursor") is False
    assert cfg.get("tools", "editor") == "/Applications/TextEdit.app"
    assert cfg.get("tools", "editor_enabled") is True
    assert cfg.get("tools", "editor_params") == "%f"

    # Test load_settings
    page._font_size_spin.setValue(12)
    page.load_settings()
    assert page._font_size_spin.value() == 18
    assert page._tab_spin.value() == 6
    assert page._edge_spin.value() == 100
    assert page._indent_spin.value() == 4
    assert page._wordwrap_check.isChecked() is True
    assert page._findcursor_check.isChecked() is False
    assert page._external_group.enabled_check.isChecked() is True
    assert page._external_group.path_edit.text() == "/Applications/TextEdit.app"


def test_code_editor_applies_settings(qtbot):
    """Test that CodeEditorWidget applies font, tab width, right edge, block indent, and word wrap."""
    cfg = Config()
    cfg.set("editor", "font_name", "Courier")
    cfg.set("editor", "font_size", 16)
    cfg.set("editor", "tab_width", 5)
    cfg.set("editor", "right_edge", 120)
    cfg.set("editor", "block_indent", 3)
    cfg.set("editor", "word_wrap", True)
    cfg.set("editor", "find_word_at_cursor", True)

    widget = CodeEditorWidget()
    widget.apply_editor_settings(cfg)
    qtbot.addWidget(widget)

    assert widget.font().pointSize() == 16
    assert widget.tab_size == 5
    assert widget._right_edge == 120
    assert widget._block_indent == 3
    assert widget.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
    assert widget.is_word_wrap_enabled is True
    assert widget._find_word_at_cursor is True

    # Toggle wrap off
    cfg.set("editor", "word_wrap", False)
    widget.apply_editor_settings(cfg)
    assert widget.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap
    assert widget.is_word_wrap_enabled is False


def test_code_editor_block_indent(qtbot):
    """Test that CodeEditorWidget indent_selection and unindent_selection use block_indent."""
    cfg = Config()
    cfg.set("editor", "block_indent", 3)
    cfg.set("editor", "tab_width", 8)

    widget = CodeEditorWidget()
    widget.apply_editor_settings(cfg)
    qtbot.addWidget(widget)
    widget.setPlainText("Line 1\nLine 2")

    # Select all text
    cursor = widget.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    widget.setTextCursor(cursor)

    widget.indent_selection()
    assert widget.toPlainText() == "   Line 1\n   Line 2"

    widget.unindent_selection()
    assert widget.toPlainText() == "Line 1\nLine 2"


def test_editor_window_wrap_action_sync(qtbot, tmp_path):
    """Test that EditorWindow action_wrap reflects editor/word_wrap setting."""
    cfg = Config()
    cfg.set("editor", "word_wrap", True)

    win = EditorWindow()
    qtbot.addWidget(win)

    assert win._action_wrap.isChecked() is True
    assert win.code_editor.is_word_wrap_enabled is True

    win._action_wrap.trigger()
    assert win._action_wrap.isChecked() is False
    assert win.code_editor.is_word_wrap_enabled is False
    win.close()


def test_editor_window_find_word_at_cursor(qtbot):
    """Test that show_find populates search input from cursor word when enabled."""
    cfg = Config()
    cfg.set("editor", "find_word_at_cursor", True)

    win = EditorWindow()
    qtbot.addWidget(win)
    win.code_editor.setPlainText("alpha beta gamma")

    # Place cursor at "beta"
    cursor = win.code_editor.textCursor()
    cursor.setPosition(7)
    win.code_editor.setTextCursor(cursor)

    win.show_find()
    assert win.replace_bar.search_input.text() == "beta"

    # Now disable find_word_at_cursor
    win.replace_bar.search_input.clear()
    cfg.set("editor", "find_word_at_cursor", False)
    win.code_editor.apply_editor_settings(cfg)

    win.show_find()
    assert win.replace_bar.search_input.text() == ""
    win.close()


def test_external_editor_needs_a_path_to_be_enabled(qtbot):
    """Ticking 'external editor' without choosing an application leaves it off."""
    cfg = Config()
    page = EditorPage()
    qtbot.addWidget(page)
    page._external_group.enabled_check.setChecked(True)
    page._external_group.path_edit.setText("   ")
    page.save_settings()
    assert cfg.get("tools", "editor_enabled") is False
    cfg.set("tools", "editor", "")
