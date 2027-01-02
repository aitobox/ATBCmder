"""
CodeViewerWidget — Enhanced code/text viewer widget with line numbers gutter,
current line highlighting, word wrap toggle, font zoom, and goto-line navigation.
"""
from __future__ import annotations

import weakref
from typing import Any, Optional

from PySide6.QtCore import Qt, QRect, QSize
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QPainter, QPaintEvent,
    QResizeEvent, QWheelEvent, QKeyEvent, QMouseEvent, QTextFormat, QTextOption
)
from PySide6.QtWidgets import (
    QWidget, QPlainTextEdit, QTextEdit
)



class LineNumberArea(QWidget):
    """Gutter area widget displaying line numbers for CodeViewerWidget."""

    def __init__(self, editor: CodeViewerWidget) -> None:
        super().__init__(editor)
        self._editor_ref: weakref.ReferenceType[CodeViewerWidget] = weakref.ref(editor)

    @property
    def _editor(self) -> Optional[CodeViewerWidget]:
        return self._editor_ref()

    def sizeHint(self) -> QSize:
        editor = self._editor
        return QSize(editor.line_number_area_width() if editor is not None else 0, 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        editor = self._editor
        if editor is not None:
            editor.line_number_area_paint_event(event)


class CodeViewerWidget(QPlainTextEdit):
    """A customized QPlainTextEdit widget providing line numbers gutter,

    current line highlight, font zoom, word wrap toggle, and navigation.
    """

    MIN_FONT_SIZE: int = 6
    MAX_FONT_SIZE: int = 72
    DEFAULT_FONT_SIZE: int = 12

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._line_numbers_visible: bool = True
        self._is_word_wrap_enabled: bool = False
        self._default_font_size: int = self.DEFAULT_FONT_SIZE
        self._left_margin: int = 4
        self._show_caret: bool = True
        self._auto_copy: bool = False  # opt-in via viewer.auto_copy
        self._max_text_width: int = 1024

        self._bookmarks: set[int] = set()  # block numbers

        # Set default monospace font
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(self._default_font_size)
        self.setFont(font)

        # Default line wrap mode: NoWrap
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        # Line number area gutter
        self._line_number_area = LineNumberArea(self)

        # Connect document / cursor signals
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)

        # Initial layout setup
        self.update_line_number_area_width(0)
        self.highlight_current_line()
        self.apply_viewer_settings()

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Apply viewer options configured in settings dialog."""
        if cfg is None:
            try:
                from ...core.config import Config
                cfg = Config()
            except Exception:
                cfg = None

        if cfg is None:
            return

        font_name = cfg.get("viewer", "font_name", default="")
        font_size = int(cfg.get("viewer", "font_size", default=14))
        font_size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, font_size))

        if font_name:
            font = QFont(font_name)
        else:
            font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(font_size)
        self._default_font_size = font_size
        self.setFont(font)

        wrap = bool(cfg.get("viewer", "wrap_text", default=False))
        self.toggle_word_wrap(wrap)

        tab_size = int(cfg.get("viewer", "tab_size", default=8))
        tab_size = max(1, min(32, tab_size))
        char_w = self.fontMetrics().horizontalAdvance(' ')
        if char_w > 0:
            self.setTabStopDistance(tab_size * char_w)

        left_margin = int(cfg.get("viewer", "left_margin", default=4))
        self._left_margin = max(0, left_margin)
        self.document().setDocumentMargin(self._left_margin)
        self.update_line_number_area_width(0)

        show_caret = bool(cfg.get("viewer", "show_caret", default=True))
        self._show_caret = show_caret
        if show_caret:
            self.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
            self.setCursorWidth(1)
        else:
            self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.setCursorWidth(0)

        self._auto_copy = bool(cfg.get("viewer", "auto_copy", default=False))
        self._max_text_width = int(cfg.get("viewer", "max_text_width", default=1024))

    def setPlainText(self, text: str) -> None:
        """Set plain text directly without injecting synthetic line breaks."""
        super().setPlainText(text)

    @property
    def line_numbers_visible(self) -> bool:
        """Return whether the line numbers gutter is currently visible."""
        return self._line_numbers_visible

    @property
    def is_word_wrap_enabled(self) -> bool:
        """Return whether word wrap mode is enabled."""
        return self._is_word_wrap_enabled

    def line_number_area_width(self) -> int:
        """Calculate the width in pixels needed for the line number area gutter."""
        if not self._line_numbers_visible:
            return 0

        digits = max(1, len(str(max(1, self.blockCount()))))
        char_width = self.fontMetrics().horizontalAdvance('9')
        # Digits width plus left & right padding and left_margin
        space = 8 + char_width * digits + getattr(self, "_left_margin", 4) + 4
        return space

    def update_line_number_area_width(self, new_block_count: int = 0) -> None:
        """Update viewport margins to make room for the line number area gutter."""
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, rect: QRect, dy: int) -> None:
        """Handle scroll and update requests for the line number area."""
        if not self._line_numbers_visible:
            return

        if dy != 0:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(0, rect.y(), self._line_number_area.width(), rect.height())

        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Position the line number area gutter on widget resize."""
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def line_number_area_paint_event(self, event: QPaintEvent) -> None:
        """Paint line numbers inside the gutter area."""
        if not self._line_numbers_visible:
            return

        painter = QPainter(self._line_number_area)
        palette = self.palette()

        # Determine theme-friendly gutter background & foreground colors
        base_bg = palette.color(self.backgroundRole())
        is_dark = base_bg.lightness() < 128
        if is_dark:
            gutter_bg = palette.color(self.backgroundRole()).lighter(110)
            text_color = QColor("#8b949e")
        else:
            gutter_bg = palette.color(self.backgroundRole()).darker(105)
            text_color = QColor("#6e7781")

        painter.fillRect(event.rect(), gutter_bg)

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        font = self.font()
        painter.setFont(font)
        painter.setPen(text_color)

        area_width = self._line_number_area.width()
        font_height = self.fontMetrics().height()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number_str = str(block_number + 1)
                painter.drawText(
                    0,
                    top,
                    area_width - 6,
                    font_height,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    number_str,
                )

                if block_number in self._bookmarks:
                    size = max(4, font_height // 3)
                    painter.setBrush(palette.highlight())
                    painter.drawEllipse(2, top + (font_height - size) // 2, size, size)

            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1

    def highlight_current_line(self) -> None:
        """Highlight the full line where the text cursor currently resides."""
        extra_selections: list[QTextEdit.ExtraSelection] = []

        selection = QTextEdit.ExtraSelection()
        palette = self.palette()
        base_bg = palette.color(self.backgroundRole())
        is_dark = base_bg.lightness() < 128

        if is_dark:
            line_color = QColor(48, 56, 70)
        else:
            line_color = QColor(235, 243, 255)

        selection.format.setBackground(line_color)
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        extra_selections.append(selection)

        self.setExtraSelections(extra_selections)

    def toggle_line_numbers(self, visible: bool) -> None:
        """Show or hide the line number gutter."""
        self._line_numbers_visible = visible
        self._line_number_area.setVisible(visible)
        self.update_line_number_area_width(0)
        if visible:
            self._line_number_area.update()

    # -- whitespace, bookmarks and hidden lines ----------------------------

    @property
    def whitespace_visible(self) -> bool:
        return bool(self.document().defaultTextOption().flags() & QTextOption.Flag.ShowTabsAndSpaces)

    def set_whitespace_visible(self, visible: bool) -> None:
        """Draw marks for spaces, tabs and line ends."""
        option = self.document().defaultTextOption()
        marks = QTextOption.Flag.ShowTabsAndSpaces | QTextOption.Flag.ShowLineAndParagraphSeparators
        option.setFlags(option.flags() | marks if visible else option.flags() & ~marks)
        self.document().setDefaultTextOption(option)

    def set_bookmarks(self, lines: set[int]) -> None:
        """Use *lines* (block numbers) as bookmarks; toggling changes this very set."""
        self._bookmarks = lines
        self._line_number_area.update()

    def toggle_bookmark(self) -> bool:
        """Mark or unmark the current line; True when it is marked now."""
        line = self.textCursor().blockNumber()
        self._bookmarks ^= {line}
        self._line_number_area.update()
        return line in self._bookmarks

    def go_to_bookmark(self, step: int) -> bool:
        """Go to the next bookmark (or previous, when *step* is negative), starting over at the end."""
        if not self._bookmarks:
            return False
        line, marks = self.textCursor().blockNumber(), sorted(self._bookmarks)
        if step > 0:
            target = next((mark for mark in marks if mark > line), marks[0])
        else:
            target = next((mark for mark in reversed(marks) if mark < line), marks[-1])
        return self.goto_line(target + 1)

    def lines_changed(self) -> None:
        """Lay out again after lines were hidden or shown."""
        layout = self.document().documentLayout()
        layout.documentSizeChanged.emit(layout.documentSize())
        self.viewport().update()
        self._line_number_area.update()

    def toggle_word_wrap(self, wrap: bool) -> None:
        """Toggle word wrap on or off."""
        self._is_word_wrap_enabled = wrap
        if wrap:
            self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        else:
            self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

    def toggle_caret(self, enabled: bool | None = None) -> None:
        """Toggle or set whether caret is visible and keyboard selection is enabled."""
        if enabled is None:
            self._show_caret = not self._show_caret
        else:
            self._show_caret = enabled

        if self._show_caret:
            self.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
            self.setCursorWidth(1)
        else:
            self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.setCursorWidth(0)

    @property
    def font_point_size(self) -> int:
        """Return the current font point size, falling back to fontInfo or default."""
        ps = self.font().pointSize()
        if ps > 0:
            return ps
        info_ps = self.fontInfo().pointSize()
        if info_ps > 0:
            return info_ps
        return self._default_font_size

    def zoom_in(self) -> None:
        """Increase the editor font size."""
        current_font = self.font()
        current_size = self.font_point_size
        if current_size < self.MAX_FONT_SIZE:
            current_font.setPointSize(current_size + 1)
            self.setFont(current_font)
            self.update_line_number_area_width(0)

    def zoom_out(self) -> None:
        """Decrease the editor font size."""
        current_font = self.font()
        current_size = self.font_point_size
        if current_size > self.MIN_FONT_SIZE:
            current_font.setPointSize(current_size - 1)
            self.setFont(current_font)
            self.update_line_number_area_width(0)

    def zoom_reset(self) -> None:
        """Reset the editor font size to the configured default."""
        current_font = self.font()
        current_font.setPointSize(self._default_font_size)
        self.setFont(current_font)
        self.update_line_number_area_width(0)

    def goto_line(self, line_number: int) -> bool:
        """Navigate to the specified 1-based line number.

        Args:
            line_number: 1-based integer line number.

        Returns:
            True if line number was valid and navigated to, False otherwise.
        """
        if line_number < 1 or line_number > self.document().blockCount():
            return False

        block = self.document().findBlockByNumber(line_number - 1)
        if not block.isValid():
            return False

        cursor = self.textCursor()
        cursor.setPosition(block.position())
        self.setTextCursor(cursor)
        self.centerCursor()
        return True

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Handle font zoom on Ctrl/Cmd+Wheel."""
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoom_in()
            elif delta < 0:
                self.zoom_out()
            event.accept()
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle keyboard shortcuts for zooming (Ctrl/Cmd+=, Ctrl/Cmd+-, Ctrl/Cmd+0)."""
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            if event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self.zoom_in()
                event.accept()
                return
            elif event.key() == Qt.Key.Key_Minus:
                self.zoom_out()
                event.accept()
                return
            elif event.key() == Qt.Key.Key_0:
                self.zoom_reset()
                event.accept()
                return

        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        self._handle_auto_copy()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        super().keyReleaseEvent(event)
        if event.key() in (Qt.Key.Key_Shift, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._handle_auto_copy()

    def _handle_auto_copy(self) -> None:
        if getattr(self, "_auto_copy", False) and self.textCursor().hasSelection():
            text = self.textCursor().selectedText().replace("\u2029", "\n")
            if text:
                from PySide6.QtWidgets import QApplication
                cb = QApplication.clipboard()
                if cb is not None:
                    cb.setText(text)
