"""
CodeEditorWidget — Enhanced code and text editor widget.

Provides smart auto-indentation on Enter, block indentation and unindentation
(Tab / Shift+Tab), Pygments syntax highlighting, line numbers gutter, font zoom,
and word wrap toggle.
"""
from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QKeyEvent, QPainter, QPaintEvent,
    QTextCursor, QTextFormat, QTextOption,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from ..universal_viewer.code_viewer import CodeViewerWidget
from ..universal_viewer.highlighter_pygments import PygmentsHighlighter
from . import line_actions

_OPEN_TO_CLOSE: dict[str, str] = {"(": ")", "[": "]", "{": "}"}
_CLOSE_TO_OPEN: dict[str, str] = {")": "(", "]": "[", "}": "{"}
MAX_BRACKET_SCAN: int = 20000
MAX_INDENT_GUIDE_LEVELS: int = 64


class CodeEditorWidget(CodeViewerWidget):
    """Enhanced code editor widget with smart indentation, block indentation,

    Pygments syntax highlighting, line numbers gutter, and navigation.
    """

    DEFAULT_TAB_SIZE: int = 4
    read_only_changed = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None, tab_size: int = DEFAULT_TAB_SIZE) -> None:
        super().__init__(parent)
        # The viewer splits very long lines for display; an editable buffer must hold the
        # file verbatim, or saving would insert line breaks into it (#232).
        self._max_text_width = 0
        # Auto-copy on selection is a viewer-only preference (gViewerAutoCopy); in the editor it
        # would overwrite the clipboard before Cmd+V could replace the selection (#360).
        self._auto_copy = False
        self.setReadOnly(False)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setCursorWidth(1)
        self._tab_size: int = max(1, tab_size)
        self._use_spaces: bool = True
        self._right_edge: int = 0
        self._block_indent: int = 0
        self._find_word_at_cursor: bool = True
        self._auto_indent: bool = True
        self._show_indent_guides: bool = True
        self._show_whitespace: bool = False

        # Pygments syntax highlighter
        self.highlighter: PygmentsHighlighter = PygmentsHighlighter(self.document())

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Override to prevent viewer settings (e.g. show_caret=False) from affecting editor."""
        pass

    def _handle_auto_copy(self) -> None:
        """Never copy selections to the clipboard in the editor (#360)."""

    def apply_editor_settings(self, cfg: Any = None) -> None:
        """Apply editor configuration options from settings dialog."""
        self.setCursorWidth(1)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        if cfg is None:
            try:
                from ...core.config import Config
                cfg = Config()
            except Exception:
                cfg = None
        if cfg is None:
            return

        font_name = cfg.get("editor", "font_name", default="")
        font_size = int(cfg.get("editor", "font_size", default=14))
        font_size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, font_size))
        if font_name:
            font = QFont(font_name)
        else:
            font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(font_size)
        self._default_font_size = font_size
        self.setFont(font)

        tab_width = int(cfg.get("editor", "tab_width", default=8))
        self.tab_size = max(1, min(32, tab_width))
        char_w = self.fontMetrics().horizontalAdvance(' ')
        if char_w > 0:
            self.setTabStopDistance(self.tab_size * char_w)

        self._right_edge = int(cfg.get("editor", "right_edge", default=80))
        self._block_indent = int(cfg.get("editor", "block_indent", default=2))

        word_wrap = bool(cfg.get("editor", "word_wrap", default=False))
        self.toggle_word_wrap(word_wrap)

        self._auto_indent = bool(cfg.get("editor", "auto_indent", default=True))
        self._find_word_at_cursor = bool(cfg.get("editor", "find_word_at_cursor", default=True))

    def _is_dark_editor_theme(self) -> bool:
        """Return True when dark styling should be used for editor overlays."""
        if hasattr(self, "highlighter") and self.highlighter.is_dark:
            return True
        return self.palette().color(self.backgroundRole()).lightness() < 128

    def _leading_indent_columns(self, text: str) -> int:
        """Compute visual leading whitespace width (expanding tabs to tab_size stops)."""
        tab_size = max(1, self._tab_size)
        cols = 0
        for ch in text:
            if ch == " ":
                cols += 1
            elif ch == "\t":
                cols += tab_size - (cols % tab_size)
            else:
                break
        return cols

    def _paint_indent_guides(self, painter: QPainter, event: QPaintEvent) -> None:
        """Paint subtle vertical indent guide lines for leading indentation."""
        if not getattr(self, "_show_indent_guides", True):
            return
        step = max(1, self._tab_size)
        char_w = self.fontMetrics().horizontalAdvance(" ")
        if char_w <= 0:
            return

        is_dark = self._is_dark_editor_theme()
        guide_color = QColor(255, 255, 255, 28) if is_dark else QColor(0, 0, 0, 26)
        painter.setPen(guide_color)

        base_x = self.contentOffset().x() + self.document().documentMargin()
        vp_width = self.viewport().width()
        clip_top = event.rect().top()
        clip_bottom = event.rect().bottom()

        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid() and top <= clip_bottom:
            block_height = self.blockBoundingRect(block).height()
            bottom = top + block_height
            if block.isVisible() and bottom >= clip_top:
                text = block.text()
                if text and text[0] in (" ", "\t"):
                    leading_cols = self._leading_indent_columns(text)
                    max_col = min(leading_cols, step * MAX_INDENT_GUIDE_LEVELS)
                    y1 = int(top)
                    y2 = int(bottom)
                    col = step
                    while col < max_col:
                        gx = round(base_x + col * char_w)
                        if 0 <= gx <= vp_width:
                            painter.drawLine(gx, y1, gx, y2)
                        col += step
                    if leading_cols >= step:
                        gx0 = round(base_x)
                        if 0 <= gx0 <= vp_width:
                            painter.drawLine(gx0, y1, gx0, y2)
            block = block.next()
            top = bottom

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        draw_edge = getattr(self, "_right_edge", 0) > 0
        draw_guides = getattr(self, "_show_indent_guides", True)
        if not (draw_edge or draw_guides):
            return

        painter = QPainter(self.viewport())
        try:
            if draw_guides:
                self._paint_indent_guides(painter, event)
            if draw_edge:
                char_w = self.fontMetrics().horizontalAdvance(" ")
                if char_w > 0:
                    x = round(
                        self.contentOffset().x()
                        + self.document().documentMargin()
                        + self._right_edge * char_w
                    )
                    if 0 <= x <= self.viewport().width():
                        painter.setPen(QColor(128, 128, 128, 60))
                        painter.drawLine(x, 0, x, self.viewport().height())
        finally:
            painter.end()

    @property
    def tab_size(self) -> int:
        """Return the number of spaces per tab indentation level."""
        return self._tab_size

    @tab_size.setter
    def tab_size(self, size: int) -> None:
        """Set the number of spaces per tab indentation level."""
        self._tab_size = max(1, size)
        char_w = self.fontMetrics().horizontalAdvance(" ")
        if char_w > 0:
            self.setTabStopDistance(self._tab_size * char_w)
        self.viewport().update()

    @property
    def use_spaces(self) -> bool:
        """Return True when Tab inserts spaces rather than literal tab characters."""
        return self._use_spaces

    @use_spaces.setter
    def use_spaces(self, enabled: bool) -> None:
        self._use_spaces = bool(enabled)

    def set_indent_settings(self, use_spaces: bool, tab_size: int) -> None:
        """Update indentation style (spaces vs tabs) and tab width."""
        self._use_spaces = bool(use_spaces)
        self._block_indent = max(1, min(32, int(tab_size)))
        self.tab_size = self._block_indent

    @property
    def show_indent_guides(self) -> bool:
        """Return whether vertical indent guides are painted."""
        return self._show_indent_guides

    def set_show_indent_guides(self, enabled: bool) -> None:
        """Enable or disable vertical indent guides."""
        self._show_indent_guides = bool(enabled)
        self.viewport().update()

    @property
    def show_whitespace(self) -> bool:
        """Return whether whitespace and EOL markers are currently shown."""
        return self._show_whitespace

    def set_show_whitespace(self, enabled: bool) -> None:
        """Show or hide visible whitespace (spaces/tabs) and line ending markers."""
        self._show_whitespace = bool(enabled)
        doc = self.document()
        opt = doc.defaultTextOption()
        flags = opt.flags()
        ws_flags = (
            QTextOption.Flag.ShowTabsAndSpaces
            | QTextOption.Flag.ShowLineAndParagraphSeparators
        )
        if self._show_whitespace:
            flags |= ws_flags
        else:
            flags &= ~ws_flags
        opt.setFlags(flags)
        doc.setDefaultTextOption(opt)
        self.viewport().update()

    def toggle_whitespace(self, enabled: bool | None = None) -> bool:
        """Toggle or explicitly set visible whitespace/EOL markers."""
        target = (not self._show_whitespace) if enabled is None else bool(enabled)
        self.set_show_whitespace(target)
        return self._show_whitespace

    def find_matching_bracket(self, max_scan: int = MAX_BRACKET_SCAN) -> tuple[int, int] | None:
        """Find matching ``() [] {}`` positions around the cursor, or ``None``.

        Uses ``QTextDocument.characterAt()`` with a bounded scan window so huge
        files remain responsive.
        """
        doc = self.document()
        total = max(0, doc.characterCount() - 1)
        if total <= 1:
            return None

        cursor_pos = self.textCursor().position()
        probe_positions: list[int] = []
        if 0 <= cursor_pos < total:
            probe_positions.append(cursor_pos)
        if cursor_pos - 1 >= 0 and cursor_pos - 1 < total:
            probe_positions.append(cursor_pos - 1)

        for start_pos in probe_positions:
            ch = doc.characterAt(start_pos)
            if ch in _OPEN_TO_CLOSE:
                target = _OPEN_TO_CLOSE[ch]
                depth = 0
                limit = min(total, start_pos + max_scan + 1)
                for idx in range(start_pos, limit):
                    c = doc.characterAt(idx)
                    if c == ch:
                        depth += 1
                    elif c == target:
                        depth -= 1
                        if depth == 0:
                            return (start_pos, idx)
                continue
            if ch in _CLOSE_TO_OPEN:
                target = _CLOSE_TO_OPEN[ch]
                depth = 0
                limit = max(-1, start_pos - max_scan - 1)
                for idx in range(start_pos, limit, -1):
                    c = doc.characterAt(idx)
                    if c == ch:
                        depth += 1
                    elif c == target:
                        depth -= 1
                        if depth == 0:
                            return (idx, start_pos)
                continue
        return None

    def bracket_match_selections(self) -> list[QTextEdit.ExtraSelection]:
        """Build ExtraSelection highlights for a matching bracket pair at cursor."""
        pair = self.find_matching_bracket()
        if pair is None:
            return []

        is_dark = self._is_dark_editor_theme()
        bg = QColor(90, 140, 210, 110) if is_dark else QColor(147, 197, 253, 150)
        fg = QColor("#FFFFFF") if is_dark else QColor("#0F172A")

        selections: list[QTextEdit.ExtraSelection] = []
        for pos in pair:
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(bg)
            sel.format.setForeground(fg)
            sel.format.setFontWeight(QFont.Weight.Bold)
            cursor = QTextCursor(self.document())
            cursor.setPosition(pos)
            cursor.setPosition(pos + 1, QTextCursor.MoveMode.KeepAnchor)
            sel.cursor = cursor
            selections.append(sel)
        return selections

    def highlight_current_line(self) -> None:
        """Highlight the current line and any matching bracket pair."""
        extra_selections: list[QTextEdit.ExtraSelection] = []
        is_dark = self._is_dark_editor_theme()
        line_color = QColor(48, 56, 70) if is_dark else QColor(235, 243, 255)

        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(line_color)
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        extra_selections.append(selection)
        extra_selections.extend(self.bracket_match_selections())

        self.setExtraSelections(extra_selections)

    def duplicate_lines(self) -> bool:
        """Duplicate current line or selected lines (single undo step)."""
        return line_actions.duplicate_lines(self)

    def move_lines_up(self) -> bool:
        """Move current line or selected lines up by one line (single undo step)."""
        return line_actions.move_lines_up(self)

    def move_lines_down(self) -> bool:
        """Move current line or selected lines down by one line (single undo step)."""
        return line_actions.move_lines_down(self)

    def toggle_comment(self, language: str = "", filepath: str = "") -> bool:
        """Toggle language-aware line comments on current line or selection."""
        lang = language or (
            self.highlighter.current_language if hasattr(self, "highlighter") else ""
        )
        return line_actions.toggle_comment(self, language=lang, filepath=filepath)

    def sort_lines(self) -> bool:
        """Sort selected lines, or all lines if there is no selection."""
        return line_actions.sort_lines(self)

    def trim_trailing_whitespace(self) -> bool:
        """Strip trailing spaces/tabs from selected lines or the entire document."""
        return line_actions.trim_trailing_whitespace(self)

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

    def setReadOnly(self, ro: bool) -> None:
        was = self.isReadOnly()
        super().setReadOnly(ro)
        if was != self.isReadOnly():
            self.read_only_changed.emit(self.isReadOnly())

    def set_theme(self, is_dark: bool) -> None:
        """Switch syntax highlighter theme between light and dark modes.

        Args:
            is_dark: True for dark mode (e.g. Monokai), False for light mode.
        """
        self.highlighter.set_theme(is_dark)
        self.highlight_current_line()

    def insert_tab(self) -> None:
        """Insert indentation spaces or a literal tab at the current cursor position."""
        if self.isReadOnly():
            return
        cursor = self.textCursor()
        cursor.insertText(" " * self._tab_size if self._use_spaces else "\t")
        self.setTextCursor(cursor)

    def auto_indent_newline(self) -> None:
        """Insert a newline and automatically match the leading whitespace of the current line."""
        if self.isReadOnly():
            return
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
        """Indent selected block(s) by inserting block_indent spaces at the beginning of each line."""
        if self.isReadOnly():
            return
        cursor = self.textCursor()
        doc = self.document()
        indent_step = self._block_indent if getattr(self, "_block_indent", 0) > 0 else self._tab_size
        indent_unit = (" " * indent_step) if self._use_spaces else "\t"
        unit_len = len(indent_unit)

        if not cursor.hasSelection():
            # Indent current single line at start of block
            cursor.beginEditBlock()
            try:
                start_pos = cursor.position()
                cursor.movePosition(QTextCursor.MoveOperation.StartOfLine)
                cursor.insertText(indent_unit)
                cursor.setPosition(start_pos + unit_len)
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

        end_block_num = end_block.blockNumber()

        num_indented_blocks = 0

        cursor.beginEditBlock()
        try:
            block = start_block
            while block.isValid() and block.blockNumber() <= end_block_num:
                edit_cursor = QTextCursor(block)
                edit_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                edit_cursor.insertText(indent_unit)
                num_indented_blocks += 1
                block = block.next()
        finally:
            cursor.endEditBlock()

        # Re-establish the selection covering the shifted text
        new_cursor = QTextCursor(doc)
        new_start = sel_start + unit_len
        new_end = sel_end + (num_indented_blocks * unit_len)
        new_cursor.setPosition(new_start)
        new_cursor.setPosition(new_end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(new_cursor)

    def unindent_selection(self) -> None:
        """Unindent selected block(s) by removing up to block_indent leading spaces or 1 tab per line."""
        if self.isReadOnly():
            return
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
        limit = self._block_indent if getattr(self, "_block_indent", 0) > 0 else self._tab_size
        spaces = 0
        for ch in text:
            if ch == " " and spaces < limit:
                spaces += 1
            else:
                break
        return spaces

    def _handle_home_key(self, event: QKeyEvent) -> None:
        """Move cursor to start of line (Smart Home: toggle between first non-ws and col 0),

        or document start if Ctrl/Cmd modifier is held.
        """
        cursor = self.textCursor()
        move_mode = (
            QTextCursor.MoveMode.KeepAnchor
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            else QTextCursor.MoveMode.MoveAnchor
        )

        # Document start: Ctrl+Home or Cmd+Home
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            cursor.movePosition(QTextCursor.MoveOperation.Start, move_mode)
            self.setTextCursor(cursor)
            self.ensureCursorVisible()
            return

        # Smart Home for line start
        block = cursor.block()
        block_text = block.text()
        block_pos = block.position()
        current_pos = cursor.position()

        leading_len = len(block_text) - len(block_text.lstrip(" \t"))
        first_non_ws_pos = block_pos + leading_len

        temp_cursor = QTextCursor(cursor)
        temp_cursor.movePosition(QTextCursor.MoveOperation.StartOfLine)
        visual_line_start = temp_cursor.position()

        # If wrapped and cursor is on a continuation visual line
        if visual_line_start > block_pos:
            if current_pos == visual_line_start:
                target_pos = first_non_ws_pos if first_non_ws_pos > block_pos else block_pos
            else:
                target_pos = visual_line_start
        else:
            # On the first visual line or unwrapped line
            if leading_len == 0 or leading_len == len(block_text):
                target_pos = block_pos
            elif current_pos == first_non_ws_pos:
                target_pos = block_pos
            else:
                target_pos = first_non_ws_pos

        cursor.setPosition(target_pos, move_mode)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _handle_end_key(self, event: QKeyEvent) -> None:
        """Move cursor to end of line, or document end if Ctrl/Cmd modifier is held."""
        cursor = self.textCursor()
        move_mode = (
            QTextCursor.MoveMode.KeepAnchor
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            else QTextCursor.MoveMode.MoveAnchor
        )

        # Document end: Ctrl+End or Cmd+End
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            cursor.movePosition(QTextCursor.MoveOperation.End, move_mode)
            self.setTextCursor(cursor)
            self.ensureCursorVisible()
            return

        # Line end
        current_pos = cursor.position()
        temp_cursor = QTextCursor(cursor)
        temp_cursor.movePosition(QTextCursor.MoveOperation.EndOfLine)
        visual_line_end = temp_cursor.position()

        temp_cursor2 = QTextCursor(cursor)
        temp_cursor2.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        block_end = temp_cursor2.position()

        if current_pos == visual_line_end and visual_line_end < block_end:
            target_pos = block_end
        else:
            target_pos = visual_line_end

        cursor.setPosition(target_pos, move_mode)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle custom editor key events (Enter, Tab, Shift+Tab/Backtab, Home, End) and delegate others."""
        key = event.key()
        modifiers = event.modifiers()

        # Home key -> line start / smart home (or doc start with Ctrl/Cmd)
        if key == Qt.Key.Key_Home:
            self._handle_home_key(event)
            event.accept()
            return

        # End key -> line end (or doc end with Ctrl/Cmd)
        if key == Qt.Key.Key_End:
            self._handle_end_key(event)
            event.accept()
            return

        if self.isReadOnly():
            super().keyPressEvent(event)
            return

        key = event.key()
        modifiers = event.modifiers()

        # Enter / Return -> auto-indent newline
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
                if getattr(self, "_auto_indent", True):
                    self.auto_indent_newline()
                else:
                    self.insertPlainText("\n")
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
