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


def test_code_editor_home_key_navigation(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("def hello():\n    val = 42\n")

    # 1. Non-indented line: cursor in middle -> Home jumps to col 0
    cursor = editor.textCursor()
    cursor.setPosition(6)  # at 'e' in 'hello'
    editor.setTextCursor(cursor)

    home_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Home,
        Qt.KeyboardModifier.NoModifier,
    )
    editor.keyPressEvent(home_event)
    assert editor.textCursor().position() == 0

    # 2. Indented line: Smart Home navigation
    # Line 2: "    val = 42\n", block pos is 13, first non-ws is 17 ('v'), col 0 is 13
    cursor.setPosition(22)  # at '4'
    editor.setTextCursor(cursor)

    # First Home -> jumps to first non-ws (17)
    editor.keyPressEvent(home_event)
    assert editor.textCursor().position() == 17

    # Second Home -> jumps to col 0 of line (13)
    editor.keyPressEvent(home_event)
    assert editor.textCursor().position() == 13

    # Third Home -> toggles back to first non-ws (17)
    editor.keyPressEvent(home_event)
    assert editor.textCursor().position() == 17


def test_code_editor_end_key_navigation(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("line1\n    indented_line2\n")

    # Cursor at col 0 of line 2 (pos 6)
    cursor = editor.textCursor()
    cursor.setPosition(6)
    editor.setTextCursor(cursor)

    end_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_End,
        Qt.KeyboardModifier.NoModifier,
    )
    editor.keyPressEvent(end_event)
    # End of line 2: "line1\n" is len 6, "    indented_line2" is len 18, so 6+18 = 24
    assert editor.textCursor().position() == 24

    # Pressing End again stays at line end
    editor.keyPressEvent(end_event)
    assert editor.textCursor().position() == 24


def test_code_editor_shift_home_and_shift_end(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("    alpha beta gamma")

    cursor = editor.textCursor()
    cursor.setPosition(10)  # inside "beta"
    editor.setTextCursor(cursor)

    shift_home_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Home,
        Qt.KeyboardModifier.ShiftModifier,
    )
    editor.keyPressEvent(shift_home_event)
    # Position 10 is start of 'beta', so from 10 to first non-whitespace (4) selects 'alpha '
    assert editor.textCursor().selectedText() == "alpha "
    assert editor.textCursor().position() == 4

    # Shift+End: selects from current anchor to end
    cursor.setPosition(4)
    editor.setTextCursor(cursor)
    shift_end_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_End,
        Qt.KeyboardModifier.ShiftModifier,
    )
    editor.keyPressEvent(shift_end_event)
    assert editor.textCursor().selectedText() == "alpha beta gamma"


def test_code_editor_ctrl_and_cmd_home_end(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("first line\nsecond line\nthird line")

    # Start in the middle
    cursor = editor.textCursor()
    cursor.setPosition(16)
    editor.setTextCursor(cursor)

    # Ctrl+Home -> start of document (0)
    ctrl_home = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Home,
        Qt.KeyboardModifier.ControlModifier,
    )
    editor.keyPressEvent(ctrl_home)
    assert editor.textCursor().position() == 0

    # Ctrl+End -> end of document
    doc_len = len(editor.toPlainText())
    ctrl_end = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_End,
        Qt.KeyboardModifier.ControlModifier,
    )
    editor.keyPressEvent(ctrl_end)
    assert editor.textCursor().position() == doc_len

    # Cmd+Home (MetaModifier on macOS) -> start of document
    cmd_home = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Home,
        Qt.KeyboardModifier.MetaModifier,
    )
    editor.keyPressEvent(cmd_home)
    assert editor.textCursor().position() == 0

    # Cmd+End (MetaModifier on macOS) -> end of document
    cmd_end = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_End,
        Qt.KeyboardModifier.MetaModifier,
    )
    editor.keyPressEvent(cmd_end)
    assert editor.textCursor().position() == doc_len

    # Ctrl+Shift+Home -> select all to document start
    ctrl_shift_home = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Home,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    editor.keyPressEvent(ctrl_shift_home)
    assert editor.textCursor().position() == 0
    assert len(editor.textCursor().selectedText()) == doc_len


def test_code_editor_home_end_readonly_mode(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("    readonly test\n")
    editor.setReadOnly(True)

    cursor = editor.textCursor()
    cursor.setPosition(10)
    editor.setTextCursor(cursor)

    home_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Home,
        Qt.KeyboardModifier.NoModifier,
    )
    editor.keyPressEvent(home_event)
    # Smart Home still works in read-only mode
    assert editor.textCursor().position() == 4

    end_event = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_End,
        Qt.KeyboardModifier.NoModifier,
    )
    editor.keyPressEvent(end_event)
    assert editor.textCursor().position() == 17


def test_code_editor_cursor_visibility_and_width(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)

    # Must be editable with 1px visible caret
    assert editor.isReadOnly() is False
    assert editor.cursorWidth() == 1
    assert editor.textInteractionFlags() == Qt.TextInteractionFlag.TextEditorInteraction

    # Viewer settings (which default to show_caret=False) must not reset cursor width to 0
    editor.apply_viewer_settings()
    assert editor.cursorWidth() == 1

    # Editor settings must keep cursor width at 1
    editor.apply_editor_settings()
    assert editor.cursorWidth() == 1




def _select_old_content(editor: CodeEditorWidget) -> None:
    editor.setPlainText("before OLD_CONTENT after")
    cursor = editor.textCursor()
    cursor.setPosition(len("before "))
    cursor.setPosition(len("before OLD_CONTENT"), QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def test_code_editor_mouse_selection_keeps_clipboard_for_paste(qtbot):
    """#360: releasing the mouse after selecting must not copy, so Cmd+V replaces the selection."""
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    QApplication.clipboard().setText("NEW_CONTENT")
    _select_old_content(editor)

    qtbot.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
    assert QApplication.clipboard().text() == "NEW_CONTENT"

    _select_old_content(editor)
    editor.paste()
    assert editor.toPlainText() == "before NEW_CONTENT after"


def test_code_editor_keyboard_selection_keeps_clipboard_for_paste(qtbot):
    """#360: Shift+Arrow selection must not copy, so Cmd+V replaces the selection."""
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    QApplication.clipboard().setText("NEW_CONTENT")
    editor.setPlainText("before OLD_CONTENT after")
    cursor = editor.textCursor()
    cursor.setPosition(len("before "))
    editor.setTextCursor(cursor)

    for _ in range(len("OLD_CONTENT")):
        qtbot.keyClick(editor, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    qtbot.keyRelease(editor, Qt.Key.Key_Shift)
    assert editor.textCursor().selectedText() == "OLD_CONTENT"
    assert QApplication.clipboard().text() == "NEW_CONTENT"

    editor.paste()
    assert editor.toPlainText() == "before NEW_CONTENT after"


def test_code_editor_ignores_viewer_auto_copy_setting(qtbot):
    """#360: viewer.auto_copy is a viewer-only preference (fviewer.pas); the editor never auto-copies."""
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    assert editor._auto_copy is False
    QApplication.clipboard().setText("NEW_CONTENT")
    _select_old_content(editor)
    editor._auto_copy = True  # even if something re-enables the flag
    editor._handle_auto_copy()
    assert QApplication.clipboard().text() == "NEW_CONTENT"


# --- #378: bracket matching, indent guides, whitespace, line actions -------

def test_code_editor_matching_bracket_highlight(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("fn(a[0], {k: (1 + 2)})")

    # Cursor at opening '(' (index 2) -> matches closing ')' at index 21
    c = editor.textCursor()
    c.setPosition(2)
    editor.setTextCursor(c)
    assert editor.find_matching_bracket() == (2, 21)
    assert len(editor.bracket_match_selections()) == 2
    assert len(editor.extraSelections()) >= 3  # current line + 2 brackets

    # Cursor right after closing ']' (index 7 -> checks index 6 ']')
    c.setPosition(7)
    editor.setTextCursor(c)
    assert editor.find_matching_bracket() == (4, 6)

    # Nested '{' at index 9 -> '}' at index 20
    c.setPosition(9)
    editor.setTextCursor(c)
    assert editor.find_matching_bracket() == (9, 20)

    # Unmatched bracket -> None
    editor.setPlainText("(unclosed")
    c = editor.textCursor()
    c.setPosition(0)
    editor.setTextCursor(c)
    assert editor.find_matching_bracket() is None
    assert editor.bracket_match_selections() == []

    # Bounded scan prevents freezing on huge spans
    editor.setPlainText("(" + "x" * 100 + ")")
    c = editor.textCursor()
    c.setPosition(0)
    editor.setTextCursor(c)
    assert editor.find_matching_bracket(max_scan=20) is None
    assert editor.find_matching_bracket(max_scan=200) == (0, 101)


def test_code_editor_indent_guides_and_whitespace_toggle(qtbot):
    from PySide6.QtGui import QTextOption

    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("def f():\n    if x:\n        return 1\n\t\tpass\n")
    editor.resize(400, 300)
    editor.show()

    # Indent guides enabled by default and paint cleanly in light & dark mode
    assert editor.show_indent_guides is True
    editor.grab()
    editor.set_theme(True)
    editor.grab()
    editor.set_show_indent_guides(False)
    assert editor.show_indent_guides is False
    editor.grab()

    # Whitespace & EOL visibility toggle
    assert editor.show_whitespace is False
    assert editor.toggle_whitespace() is True
    flags = editor.document().defaultTextOption().flags()
    assert bool(flags & QTextOption.Flag.ShowTabsAndSpaces)
    assert bool(flags & QTextOption.Flag.ShowLineAndParagraphSeparators)

    assert editor.toggle_whitespace(False) is False
    flags = editor.document().defaultTextOption().flags()
    assert not bool(flags & QTextOption.Flag.ShowTabsAndSpaces)
    assert not bool(flags & QTextOption.Flag.ShowLineAndParagraphSeparators)


def test_code_editor_indent_spaces_vs_tabs(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.set_indent_settings(use_spaces=False, tab_size=2)
    assert editor.use_spaces is False
    assert editor.tab_size == 2

    editor.setPlainText("abc")
    c = editor.textCursor()
    c.setPosition(0)
    editor.setTextCursor(c)
    editor.insert_tab()
    assert editor.toPlainText() == "\tabc"

    editor.setPlainText("a\nb")
    c = editor.textCursor()
    c.select(QTextCursor.SelectionType.Document)
    editor.setTextCursor(c)
    editor.indent_selection()
    assert editor.toPlainText() == "\ta\n\tb"


def test_code_editor_duplicate_lines_and_undo(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("one\ntwo\nthree")

    # Single line duplicate
    c = editor.textCursor()
    c.setPosition(5)  # inside "two"
    editor.setTextCursor(c)
    assert editor.duplicate_lines() is True
    assert editor.toPlainText() == "one\ntwo\ntwo\nthree"

    # Single-step undo
    editor.undo()
    assert editor.toPlainText() == "one\ntwo\nthree"

    # Multi-line selection duplicate
    c = editor.textCursor()
    c.setPosition(0)
    c.setPosition(7, QTextCursor.MoveMode.KeepAnchor)  # "one\ntwo"
    editor.setTextCursor(c)
    assert editor.duplicate_lines() is True
    assert editor.toPlainText() == "one\ntwo\none\ntwo\nthree"
    editor.undo()
    assert editor.toPlainText() == "one\ntwo\nthree"


def test_code_editor_move_lines_up_and_down(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("L1\nL2\nL3\nL4")

    # Move L1 up -> top boundary no-op
    c = editor.textCursor()
    c.setPosition(0)
    editor.setTextCursor(c)
    assert editor.move_lines_up() is False
    assert editor.toPlainText() == "L1\nL2\nL3\nL4"

    # Move L2 up -> swaps with L1
    c.setPosition(4)
    editor.setTextCursor(c)
    assert editor.move_lines_up() is True
    assert editor.toPlainText() == "L2\nL1\nL3\nL4"
    editor.undo()
    assert editor.toPlainText() == "L1\nL2\nL3\nL4"

    # Move multi-line selection (L2..L3) down -> L1, L4, L2, L3
    c = editor.textCursor()
    c.setPosition(3)
    c.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(c)
    assert editor.move_lines_down() is True
    assert editor.toPlainText() == "L1\nL4\nL2\nL3"

    # Already at bottom -> no-op
    assert editor.move_lines_down() is False

    # Undo restores in one step
    editor.undo()
    assert editor.toPlainText() == "L1\nL2\nL3\nL4"


def test_code_editor_toggle_comment_language_aware(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)

    # Python (#) multi-line toggle on & off
    editor.set_language("demo.py")
    editor.setPlainText("    a = 1\n    b = 2\n")
    c = editor.textCursor()
    c.setPosition(0)
    c.setPosition(19, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(c)

    assert editor.toggle_comment() is True
    assert editor.toPlainText() == "    # a = 1\n    # b = 2\n"
    assert editor.toggle_comment() is True
    assert editor.toPlainText() == "    a = 1\n    b = 2\n"
    editor.undo()
    assert editor.toPlainText() == "    # a = 1\n    # b = 2\n"

    # JavaScript (//)
    editor.set_language("app.js")
    editor.setPlainText("const x = 1;")
    assert editor.toggle_comment() is True
    assert editor.toPlainText() == "// const x = 1;"
    assert editor.toggle_comment() is True
    assert editor.toPlainText() == "const x = 1;"

    # SQL (--)
    editor.set_language("query.sql")
    editor.setPlainText("SELECT 1;")
    assert editor.toggle_comment() is True
    assert editor.toPlainText() == "-- SELECT 1;"

    # Unknown extension falls back to '#'
    editor.set_language("")
    editor.setPlainText("plain line")
    assert editor.toggle_comment(filepath="notes.unknownext") is True
    assert editor.toPlainText() == "# plain line"


def test_code_editor_sort_lines_and_trim_trailing_ws(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)

    # Sort entire document preserving trailing newline
    editor.setPlainText("cherry\napple\nbanana\n")
    assert editor.sort_lines() is True
    assert editor.toPlainText() == "apple\nbanana\ncherry\n"
    editor.undo()
    assert editor.toPlainText() == "cherry\napple\nbanana\n"

    # Sort only selected lines
    editor.setPlainText("header\nzebra\nant\nfooter")
    c = editor.textCursor()
    c.setPosition(7)  # start of zebra
    c.setPosition(16, QTextCursor.MoveMode.KeepAnchor)  # end of ant
    editor.setTextCursor(c)
    assert editor.sort_lines() is True
    assert editor.toPlainText() == "header\nant\nzebra\nfooter"

    # Trim trailing whitespace across whole doc
    editor.setPlainText("a   \nb\t\t\nc  \t\n")
    assert editor.trim_trailing_whitespace() is True
    assert editor.toPlainText() == "a\nb\nc\n"
    # Second call is a clean no-op
    assert editor.trim_trailing_whitespace() is False
    editor.undo()
    assert editor.toPlainText() == "a   \nb\t\t\nc  \t\n"

    # Read-only editor blocks all line actions
    editor.setReadOnly(True)
    assert editor.duplicate_lines() is False
    assert editor.move_lines_up() is False
    assert editor.move_lines_down() is False
    assert editor.toggle_comment() is False
    assert editor.sort_lines() is False
    assert editor.trim_trailing_whitespace() is False
