"""
CodeEditorWidget — Enhanced code and text editor widget.

Provides smart auto-indentation on Enter, block indentation and unindentation
(Tab / Shift+Tab), Pygments syntax highlighting, line numbers gutter, font zoom,
and word wrap toggle.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtWidgets import QWidget

from ...core.i18n import tr
from ..universal_viewer.code_viewer import CodeViewerWidget
from ..universal_viewer.highlighter_pygments import PygmentsHighlighter


class CodeEditorWidget(CodeViewerWidget):
    """Enhanced code editor widget with smart indentation, block indentation,

    Pygments syntax highlighting, line numbers gutter, and navigation.
    """

    DEFAULT_TAB_SIZE: int = 4

    def __init__(self, parent: Optional[QWidget] = None, tab_size: int = DEFAULT_TAB_SIZE) -> None:
        super().__init__(parent)
        self.setReadOnly(False)
        self._tab_size: int = max(1, tab_size)

        # Pygments syntax highlighter
        self.highlighter: PygmentsHighlighter = PygmentsHighlighter(self.document())

    @property
    def tab_size(self) -> int:
        """Return the number of spaces per tab indentation level."""
        return self._tab_size

    @tab_size.setter
    def tab_size(self, size: int) -> None:
        """Set the number of spaces per tab indentation level."""
        self._tab_size = max(1, size)

    @property
    def line_number_area(self) -> QWidget:
        """Return the line number area gutter widget."""
        return self._line_number_area

    def set_language(self, filepath_or_ext: str) -> None:
        """Set the syntax highlighting language based on filename or extension.

        Args:
            filepath_or_ext: File path, file name, or file extension (e.g. '.py', 'main.cpp').
        """
        self.highlighter.set_language(filepath_or_ext)

    def set_theme(self, is_dark: bool) -> None:
        """Switch syntax highlighter theme between light and dark modes.

        Args:
            is_dark: True for dark mode (e.g. Monokai), False for light mode.
        """
        self.highlighter.set_theme(is_dark)

    def insert_tab(self) -> None:
        """Insert indentation spaces at the current cursor position."""
        cursor = self.textCursor()
        cursor.insertText(" " * self._tab_size)
        self.setTextCursor(cursor)

    def auto_indent_newline(self) -> None:
        """Insert a newline and automatically match the leading whitespace of the current line."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        try:
            line_text = cursor.block().text()
            # Calculate leading whitespace length (spaces and tabs)
            leading_len = len(line_text) - len(line_text.lstrip(" \t"))
            indent = line_text[:leading_len]

            cursor.insertText(f"\n{indent}")
        finally:
            cursor.endEditBlock()

        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def indent_selection(self) -> None:
        """Indent selected block(s) by inserting tab_size spaces at the beginning of each line."""
        cursor = self.textCursor()
        doc = self.document()

        if not cursor.hasSelection():
            # Indent current single line at start of block
            cursor.beginEditBlock()
            try:
                start_pos = cursor.position()
                cursor.movePosition(QTextCursor.MoveOperation.StartOfLine)
                cursor.insertText(" " * self._tab_size)
                cursor.setPosition(start_pos + self._tab_size)
            finally:
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            return

        # Multi-line or range selection
        sel_start = cursor.selectionStart()
        sel_end = cursor.selectionEnd()

        start_block = doc.findBlock(sel_start)
        end_block = doc.findBlock(sel_end)

        # If selection ends precisely at the beginning of a block (offset 0),
        # do not indent that trailing block unless start_block == end_block
        if end_block.position() == sel_end and sel_end > sel_start:
            prev_block = end_block.previous()
            if prev_block.isValid() and prev_block.blockNumber() >= start_block.blockNumber():
                end_block = prev_block

        start_block_num = start_block.blockNumber()
        end_block_num = end_block.blockNumber()

        indent_str = " " * self._tab_size
        num_indented_blocks = 0

        cursor.beginEditBlock()
        try:
            block = start_block
            while block.isValid() and block.blockNumber() <= end_block_num:
                edit_cursor = QTextCursor(block)
                edit_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                edit_cursor.insertText(indent_str)
                num_indented_blocks += 1
                block = block.next()
        finally:
            cursor.endEditBlock()

        # Re-establish the selection covering the shifted text
        new_cursor = QTextCursor(doc)
        new_start = sel_start + self._tab_size
        new_end = sel_end + (num_indented_blocks * self._tab_size)
        new_cursor.setPosition(new_start)
        new_cursor.setPosition(new_end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(new_cursor)

    def unindent_selection(self) -> None:
        """Unindent selected block(s) by removing up to tab_size leading spaces or 1 tab per line."""
        cursor = self.textCursor()
        doc = self.document()

        if not cursor.hasSelection():
            # Unindent single current line
            block = cursor.block()
            text = block.text()
            removed = self._calculate_unindent_spaces(text)
            if removed > 0:
                cursor.beginEditBlock()
                try:
                    edit_cursor = QTextCursor(block)
                    edit_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                    for _ in range(removed):
                        edit_cursor.deleteChar()
                    cursor_pos = max(block.position(), cursor.position() - removed)
                    cursor.setPosition(cursor_pos)
                finally:
                    cursor.endEditBlock()
                self.setTextCursor(cursor)
            return

        sel_start = cursor.selectionStart()
        sel_end = cursor.selectionEnd()

        start_block = doc.findBlock(sel_start)
        end_block = doc.findBlock(sel_end)

        if end_block.position() == sel_end and sel_end > sel_start:
            prev_block = end_block.previous()
            if prev_block.isValid() and prev_block.blockNumber() >= start_block.blockNumber():
                end_block = prev_block

        start_block_num = start_block.blockNumber()
        end_block_num = end_block.blockNumber()

        total_removed = 0
        start_block_removed = 0

        cursor.beginEditBlock()
        try:
            block = start_block
            while block.isValid() and block.blockNumber() <= end_block_num:
                text = block.text()
                removed = self._calculate_unindent_spaces(text)
                if removed > 0:
                    edit_cursor = QTextCursor(block)
                    edit_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                    for _ in range(removed):
                        edit_cursor.deleteChar()
                    total_removed += removed
                    if block.blockNumber() == start_block_num:
                        start_block_removed = removed
                block = block.next()
        finally:
            cursor.endEditBlock()

        new_start = max(start_block.position(), sel_start - start_block_removed)
        new_end = max(new_start, sel_end - total_removed)
        new_cursor = QTextCursor(doc)
        new_cursor.setPosition(new_start)
        new_cursor.setPosition(new_end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(new_cursor)

    def _calculate_unindent_spaces(self, text: str) -> int:
        """Calculate how many leading whitespace characters should be removed."""
        if not text:
            return 0
        if text.startswith("\t"):
            return 1
        spaces = 0
        for ch in text:
            if ch == " " and spaces < self._tab_size:
                spaces += 1
            else:
                break
        return spaces

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle custom editor key events (Enter, Tab, Shift+Tab/Backtab) and delegate others."""
        if self.isReadOnly():
            super().keyPressEvent(event)
            return

        key = event.key()
        modifiers = event.modifiers()

        # Enter / Return -> auto-indent newline
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
                self.auto_indent_newline()
                event.accept()
                return

        # Tab key
        if key == Qt.Key.Key_Tab:
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                self.unindent_selection()
                event.accept()
                return

            cursor = self.textCursor()
            if cursor.hasSelection():
                start_block = self.document().findBlock(cursor.selectionStart())
                end_block = self.document().findBlock(cursor.selectionEnd())
                # If selection spans multiple lines or is a block selection
                if start_block.blockNumber() != end_block.blockNumber():
                    self.indent_selection()
                    event.accept()
                    return

            self.insert_tab()
            event.accept()
            return

        # Backtab (Shift+Tab on many platforms)
        if key == Qt.Key.Key_Backtab:
            self.unindent_selection()
            event.accept()
            return

        super().keyPressEvent(event)
