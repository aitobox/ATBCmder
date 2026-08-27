"""
Side-by-side file diff viewer dialog (F3-equivalent for compare).

Shows two files in a synchronized splitter with color-coded diff hunks,
ignore options, and hunk navigation.
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QEvent, Signal
from PySide6.QtGui import (
    QColor, QFont, QTextCharFormat, QTextCursor, QTextFormat,
    QKeySequence, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QSplitter, QStatusBar, QTextEdit,
    QToolBar, QVBoxLayout, QWidget,
)

from atbcmder.core.differ import DiffHunk, DiffType, TextDiffResult, TextDiffer
from atbcmder.core.i18n import tr


# ---------------------------------------------------------------------------
# Color scheme
# ---------------------------------------------------------------------------

_COLORS_LIGHT = {
    DiffType.ADDED:   QColor("#e6ffed"),   # light green bg
    DiffType.REMOVED: QColor("#ffeef0"),   # light red bg
    DiffType.CHANGED: QColor("#fff5b1"),   # light yellow bg
}

_COLORS_DARK = {
    DiffType.ADDED:   QColor(35, 75, 45),    # dark green bg
    DiffType.REMOVED: QColor(85, 35, 40),    # dark red bg
    DiffType.CHANGED: QColor(80, 70, 30),    # dark amber bg
}

_COLORS = _COLORS_LIGHT

_LINE_COLORS = {
    DiffType.ADDED:   QColor("#28a745"),   # green text
    DiffType.REMOVED: QColor("#d73a49"),   # red text
    DiffType.CHANGED: QColor("#e36209"),   # orange text
}


# ---------------------------------------------------------------------------
# Diff-aware text editor
# ---------------------------------------------------------------------------

class DiffEditor(QPlainTextEdit):
    """Read-only text editor that highlights diff lines."""

    def __init__(self, side: str, parent=None) -> None:
        super().__init__(parent)
        self._side = side  # "left" or "right"
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("Menlo", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self._line_formats: dict[int, QTextCharFormat] = {}

    def _is_dark_theme(self) -> bool:
        try:
            from ..core.theme_manager import ThemeManager
            if ThemeManager.instance().get_theme() == "dark":
                return True
        except Exception:
            pass
        return self.palette().color(QPalette.ColorRole.Base).lightness() < 128

    def set_lines(self, lines: list[str], hunks: list[DiffHunk]) -> None:
        """Load lines and apply diff highlighting."""
        self.setPlainText("\n".join(lines))
        self._apply_hunk_highlights(hunks)

    def _apply_hunk_highlights(self, hunks: list[DiffHunk]) -> None:
        """Highlight lines that are part of diff hunks."""
        doc = self.document()
        is_dark = self._is_dark_theme()
        color_map = _COLORS_DARK if is_dark else _COLORS_LIGHT

        for hunk in hunks:
            if self._side == "left":
                start = hunk.left_start - 1
                end = hunk.left_end - 1
            else:
                start = hunk.right_start - 1
                end = hunk.right_end - 1

            bg = color_map.get(hunk.diff_type)
            if bg is None:
                continue

            fmt = QTextCharFormat()
            fmt.setBackground(bg)

            for line_no in range(start, end + 1):
                block = doc.findBlockByNumber(line_no)
                if not block.isValid():
                    continue
                sel = QTextEdit.ExtraSelection()
                sel.format = fmt
                sel.cursor = QTextCursor(block)
                sel.cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                        QTextCursor.MoveMode.KeepAnchor)
                sel.cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock,
                                        QTextCursor.MoveMode.MoveAnchor)
                # We'll collect and set all at once
                self._line_formats[line_no] = fmt

        self._refresh_extra_selections()

    def _refresh_extra_selections(self) -> None:
        """Rebuild the extra selections list from stored formats."""
        selections = []
        doc = self.document()
        for line_no, fmt in self._line_formats.items():
            block = doc.findBlockByNumber(line_no)
            if not block.isValid():
                continue
            sel = QTextEdit.ExtraSelection()
            sel.format = fmt
            sel.cursor = QTextCursor(block)
            sel.cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                    QTextCursor.MoveMode.KeepAnchor)
            selections.append(sel)
        self.setExtraSelections(selections)

    def clear_highlights(self) -> None:
        """Remove all highlighting."""
        self._line_formats.clear()
        self.setExtraSelections([])

    def goto_line(self, line_no: int) -> None:
        """Scroll to *line_no* (1-indexed)."""
        block = self.document().findBlockByNumber(line_no - 1)
        if block.isValid():
            cursor = QTextCursor(block)
            self.setTextCursor(cursor)
            self.centerCursor()


# ---------------------------------------------------------------------------
# Line number gutter (optional — can be added later)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Main diff dialog
# ---------------------------------------------------------------------------

class DiffViewerDialog(QDialog):
    """Side-by-side file diff viewer."""

    _IGNORE_WS_DEFAULT = False
    _IGNORE_CASE_DEFAULT = False
    _IGNORE_BLANK_DEFAULT = False

    def __init__(self, left_path: str, right_path: str, parent=None) -> None:
        super().__init__(parent)
        self._left_path = left_path
        self._right_path = right_path
        self._result: TextDiffResult | None = None
        self._current_hunk_idx = -1
        self._hunk_positions: list[int] = []  # line numbers for each hunk (left side)

        self.setWindowTitle(tr("Compare — %s ↔ %s") % (
            os.path.basename(left_path), os.path.basename(right_path)))
        self.resize(1000, 650)

        self._build_ui()
        self._setup_shortcuts()
        self._compare()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        # Toolbar
        self._toolbar = QToolBar()
        self._toolbar.setMovable(False)
        layout.addWidget(self._toolbar)

        self._cb_ws = QCheckBox(tr("Ignore &whitespace"))
        self._cb_ws.setChecked(self._IGNORE_WS_DEFAULT)
        self._cb_ws.toggled.connect(self._compare)
        self._toolbar.addWidget(self._cb_ws)

        self._cb_case = QCheckBox(tr("Ignore &case"))
        self._cb_case.setChecked(self._IGNORE_CASE_DEFAULT)
        self._cb_case.toggled.connect(self._compare)
        self._toolbar.addWidget(self._cb_case)

        self._cb_blank = QCheckBox(tr("Ignore &blank lines"))
        self._cb_blank.setChecked(self._IGNORE_BLANK_DEFAULT)
        self._cb_blank.toggled.connect(self._compare)
        self._toolbar.addWidget(self._cb_blank)

        self._toolbar.addSeparator()

        self._btn_prev = QPushButton(tr("← Prev"))
        self._btn_prev.clicked.connect(self._goto_prev_hunk)
        self._toolbar.addWidget(self._btn_prev)

        self._btn_next = QPushButton(tr("Next →"))
        self._btn_next.clicked.connect(self._goto_next_hunk)
        self._toolbar.addWidget(self._btn_next)

        self._toolbar.addSeparator()

        self._lbl_hunk = QLabel(tr("No differences"))
        self._toolbar.addWidget(self._lbl_hunk)

        # Splitter with two editors
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self._splitter)

        # Left panel
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self._lbl_left = QLabel(self._left_path)
        self._lbl_left.setStyleSheet("font-weight: bold; padding: 2px;")
        left_layout.addWidget(self._lbl_left)
        self._editor_left = DiffEditor("left")
        left_layout.addWidget(self._editor_left)
        self._splitter.addWidget(left_panel)

        # Right panel
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self._lbl_right = QLabel(self._right_path)
        self._lbl_right.setStyleSheet("font-weight: bold; padding: 2px;")
        right_layout.addWidget(self._lbl_right)
        self._editor_right = DiffEditor("right")
        right_layout.addWidget(self._editor_right)
        self._splitter.addWidget(right_panel)

        # Synchronized scrolling
        self._editor_left.verticalScrollBar().valueChanged.connect(
            self._editor_right.verticalScrollBar().setValue)
        self._editor_right.verticalScrollBar().valueChanged.connect(
            self._editor_left.verticalScrollBar().setValue)

        # Status bar
        self._status = QStatusBar()
        layout.addWidget(self._status)
        self._status.showMessage(tr("Ready"))

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+Up"), self, self._goto_prev_hunk)
        QShortcut(QKeySequence("Ctrl+Down"), self, self._goto_next_hunk)
        QShortcut(QKeySequence("Escape"), self, self.close)

    # ------------------------------------------------------------------
    # Comparison
    # ------------------------------------------------------------------

    def _compare(self) -> None:
        """Run the diff and update the display."""
        differ = TextDiffer(
            ignore_whitespace=self._cb_ws.isChecked(),
            ignore_case=self._cb_case.isChecked(),
            ignore_blank=self._cb_blank.isChecked(),
        )

        left_lines = differ._read_lines(self._left_path, "utf-8")
        right_lines = differ._read_lines(self._right_path, "utf-8")

        self._result = differ.diff_lines(
            left_lines, right_lines, self._left_path, self._right_path)

        # Show files
        self._editor_left.set_lines(left_lines, self._result.hunks)
        self._editor_right.set_lines(right_lines, self._result.hunks)

        # Update hunk list
        self._hunk_positions = [h.left_start for h in self._result.hunks]
        self._current_hunk_idx = -1

        # Update status
        n = len(self._result.hunks)
        if n == 0:
            self._lbl_hunk.setText(tr("Files are identical"))
            self._status.showMessage(tr("No differences found"))
        else:
            self._lbl_hunk.setText(tr("%d differences") % n)
            self._status.showMessage(
                tr("Left: %d lines  |  Right: %d lines  |  %d differences") % (
                    self._result.total_left_lines,
                    self._result.total_right_lines,
                    n))

        self._update_nav_buttons()

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def _goto_prev_hunk(self) -> None:
        if not self._result or not self._result.hunks:
            return
        if self._current_hunk_idx <= 0:
            self._current_hunk_idx = len(self._result.hunks) - 1
        else:
            self._current_hunk_idx -= 1
        self._show_current_hunk()

    def _goto_next_hunk(self) -> None:
        if not self._result or not self._result.hunks:
            return
        if self._current_hunk_idx >= len(self._result.hunks) - 1:
            self._current_hunk_idx = 0
        else:
            self._current_hunk_idx += 1
        self._show_current_hunk()

    def _show_current_hunk(self) -> None:
        if not self._result or self._current_hunk_idx < 0:
            return
        hunk = self._result.hunks[self._current_hunk_idx]
        self._editor_left.goto_line(hunk.left_start)
        self._editor_right.goto_line(hunk.right_start)
        self._lbl_hunk.setText(
            tr("Difference %d of %d") % (
                self._current_hunk_idx + 1, len(self._result.hunks)))

    def _update_nav_buttons(self) -> None:
        has_hunks = bool(self._result and self._result.hunks)
        self._btn_prev.setEnabled(has_hunks)
        self._btn_next.setEnabled(has_hunks)
