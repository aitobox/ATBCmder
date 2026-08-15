"""Tests for CodeEditorWidget (smart indentation, block indentation, editing, syntax highlighting)."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtWidgets import QApplication

from atbcmder.ui.editor.code_editor import CodeEditorWidget


def test_code_editor_widget_init_and_indentation(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    assert editor.isReadOnly() is False
    assert editor.tab_size == 4

    editor.tab_size = 2
    assert editor.tab_size == 2
    editor.tab_size = 4

    # Test text indentation
    editor.setPlainText("line1\nline2")
    cursor = editor.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    editor.setTextCursor(cursor)

    editor.indent_selection()
    assert editor.toPlainText() == "    line1\n    line2"

    editor.unindent_selection()
    assert editor.toPlainText() == "line1\nline2"


def test_code_editor_auto_indent_newline(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("    def foo():")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)

    editor.auto_indent_newline()
    assert editor.toPlainText() == "    def foo():\n    "

    # Auto indent with tabs
    editor.setPlainText("\t\tval = 1")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)

    editor.auto_indent_newline()
    assert editor.toPlainText() == "\t\tval = 1\n\t\t"

    # Auto indent with no initial indentation
    editor.setPlainText("val = 1")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)

    editor.auto_indent_newline()
    assert editor.toPlainText() == "val = 1\n"


def test_code_editor_single_line_indent_and_unindent(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)

    # Indent single line with no selection
    editor.setPlainText("hello")
    cursor = editor.textCursor()
    cursor.setPosition(2)  # Middle of "hello"
    editor.setTextCursor(cursor)

    editor.indent_selection()
    assert editor.toPlainText() == "    hello"

    # Unindent single line with 4 spaces
    editor.unindent_selection()
    assert editor.toPlainText() == "hello"

    # Unindent with partial spaces (e.g. 2 spaces)
    editor.setPlainText("  two spaces")
    cursor = editor.textCursor()
    cursor.setPosition(4)
    editor.setTextCursor(cursor)
    editor.unindent_selection()
    assert editor.toPlainText() == "two spaces"

    # Unindent with 6 spaces -> leaves 2 spaces
    editor.setPlainText("      six spaces")
    cursor = editor.textCursor()
    cursor.setPosition(8)
    editor.setTextCursor(cursor)
    editor.unindent_selection()
    assert editor.toPlainText() == "  six spaces"

    # Unindent with tab character
    editor.setPlainText("\tone tab")
    cursor = editor.textCursor()
    cursor.setPosition(3)
    editor.setTextCursor(cursor)
    editor.unindent_selection()
    assert editor.toPlainText() == "one tab"


def test_code_editor_tab_key_events(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.show()

    # 1. Tab key without selection -> inserts 4 spaces
    editor.setPlainText("test")
    cursor = editor.textCursor()
    cursor.setPosition(0)
    editor.setTextCursor(cursor)

    tab_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Tab,
        Qt.KeyboardModifier.NoModifier,
        "\t"
    )
    editor.keyPressEvent(tab_event)
    assert editor.toPlainText() == "    test"

    # 2. Tab key with multi-line selection -> block indents
    editor.setPlainText("alpha\nbeta\ngamma")
    cursor = editor.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    editor.setTextCursor(cursor)

    editor.keyPressEvent(tab_event)
    assert editor.toPlainText() == "    alpha\n    beta\n    gamma"

    # 3. Shift+Tab with selection -> block unindents
    shift_tab_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Tab,
        Qt.KeyboardModifier.ShiftModifier,
        ""
    )
    editor.keyPressEvent(shift_tab_event)
    assert editor.toPlainText() == "alpha\nbeta\ngamma"

    # 4. Backtab key event -> unindents
    editor.setPlainText("    indent1\n    indent2")
    cursor = editor.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    editor.setTextCursor(cursor)

    backtab_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Backtab,
        Qt.KeyboardModifier.NoModifier,
        ""
    )
    editor.keyPressEvent(backtab_event)
    assert editor.toPlainText() == "indent1\nindent2"

    # 5. Return key event -> auto-indent
    editor.setPlainText("    func()")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)

    return_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier,
        "\n"
    )
    editor.keyPressEvent(return_event)
    assert editor.toPlainText() == "    func()\n    "


def test_code_editor_selection_boundary(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("line1\nline2\nline3")

    # Select from line1 start (0) to line2 start (6)
    # Line 2 should NOT be indented because selection ends at offset 0 of line 2
    cursor = editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(6, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)

    editor.indent_selection()
    assert editor.toPlainText() == "    line1\nline2\nline3"


def test_code_editor_undo_redo(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("line1\nline2")

    # Select all and indent
    cursor = editor.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    editor.setTextCursor(cursor)

    editor.indent_selection()
    assert editor.toPlainText() == "    line1\n    line2"

    # Single undo should revert entire block indentation
    editor.document().undo()
    assert editor.toPlainText() == "line1\nline2"

    # Auto-indent undo
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)
    editor.auto_indent_newline()
    assert editor.toPlainText() == "line1\nline2\n"

    editor.document().undo()
    assert editor.toPlainText() == "line1\nline2"


def test_code_editor_highlighter_and_language(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    assert editor.highlighter is not None

    editor.set_language("script.py")
    assert editor.highlighter.current_language in ("python", "py")

    editor.set_language("test.cpp")
    assert editor.highlighter.current_language in ("cpp", "c++")

    editor.set_language("")
    assert editor.highlighter.current_language == "text"

    # Theme toggle
    editor.set_theme(True)
    assert editor.highlighter.is_dark is True
    editor.set_theme(False)
    assert editor.highlighter.is_dark is False


def test_code_editor_inherited_viewer_features(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("A\nB\nC\nD\nE")

    # Line numbers
    assert editor.line_numbers_visible is True
    editor.toggle_line_numbers(False)
    assert editor.line_numbers_visible is False

    # Word wrap
    editor.toggle_word_wrap(True)
    assert editor.is_word_wrap_enabled is True

    # Goto line
    assert editor.goto_line(3) is True
    assert editor.textCursor().blockNumber() == 2

    # Zoom
    init_size = editor.font().pointSize()
    editor.zoom_in()
    assert editor.font().pointSize() == init_size + 1
    editor.zoom_reset()
    assert editor.font().pointSize() == 12
