"""
Side-by-side file diff viewer dialog (F3-equivalent for compare).

Shows two files in a synchronized splitter with color-coded diff hunks,
ignore options, hunk navigation, freeform editing, bidirectional hunk copying,
and saving changes.
"""
from __future__ import annotations

import logging
import os
import stat
import warnings
import weakref
from typing import Optional

from PySide6.QtCore import QRect, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent, QColor, QFont, QPainter, QPaintEvent, QPalette, QResizeEvent,
    QTextCharFormat, QTextCursor, QTextFormat, QKeySequence, QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QLabel,
    QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QSplitter, QStatusBar,
    QTextEdit, QToolBar, QVBoxLayout, QWidget,
)

from atbcmder.core.differ import (
    BinaryDiffer, DiffHunk, DiffType, TextDiffResult, TextDiffer, TextFileContent,
    compute_inline_diff,
)
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.overflow_toolbar import OverflowController
from atbcmder.utils.atomic_write import atomic_write_text
from atbcmder.utils.qt_utils import retire_cancelled_thread

logger = logging.getLogger(__name__)
from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from atbcmder.core.theme_metrics import insets, space

_ASYNC_DIFF_THRESHOLD = 2 * 1024 * 1024  # 2 MiB
_ORIG_READ_FILE_INFO = getattr(TextDiffer.read_file_info, "__func__", TextDiffer.read_file_info)

ErrorSpec = tuple[str, tuple[str, ...]]


def _format_read_error(spec: ErrorSpec) -> str:
    kind, args = spec
    if kind == "special":
        return safe_tr("Skipped special file '%s': not a regular file", *args)
    return safe_tr("Error reading file: %s", *args)


def _validate_readable_regular_file(path: str) -> tuple[bool, int, ErrorSpec | None]:
    """Validate that *path* resolves to an existing, readable regular file without blocking."""
    if not path:
        return False, 0, ("special", ("<empty>",))
    try:
        st = os.stat(path)
    except OSError as exc:  # Error is returned to the caller and shown.
        return False, 0, ("read_error", (f"{os.path.basename(path) or path}: {exc}",))
    if not stat.S_ISREG(st.st_mode):
        return False, 0, ("special", (path,))
    try:
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path, flags)
        try:
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode):
                return False, 0, ("special", (path,))
        finally:
            os.close(fd)
    except OSError as exc:  # Error is returned to the caller and shown.
        return False, 0, ("read_error", (f"{os.path.basename(path) or path}: {exc}",))
    return True, st.st_size, None


class _DiffLoadWorker(QThread):
    """Background worker for loading and diffing large files off the GUI thread."""

    finished_load = Signal(int, object)

    def __init__(
        self,
        generation: int,
        left_path: str,
        right_path: str,
        ignore_ws: bool,
        ignore_case: bool,
        ignore_blank: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.generation = generation
        self.left_path = left_path
        self.right_path = right_path
        self.ignore_ws = ignore_ws
        self.ignore_case = ignore_case
        self.ignore_blank = ignore_blank
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        if self._cancelled or self.isInterruptionRequested():
            return
        differ = TextDiffer(
            ignore_whitespace=self.ignore_ws,
            ignore_case=self.ignore_case,
            ignore_blank=self.ignore_blank,
        )
        left: TextFileContent = differ.read_file_info(self.left_path)
        if self._cancelled or self.isInterruptionRequested():
            return
        right: TextFileContent = differ.read_file_info(self.right_path)
        if self._cancelled or self.isInterruptionRequested():
            return

        if left.is_binary or right.is_binary:
            bdiffer = BinaryDiffer()
            bd = bdiffer.compare(self.left_path, self.right_path)
            if self._cancelled or self.isInterruptionRequested():
                return
            hash_left = bdiffer.file_hash(self.left_path)
            if self._cancelled or self.isInterruptionRequested():
                return
            hash_right = bdiffer.file_hash(self.right_path)
            if self._cancelled or self.isInterruptionRequested():
                return
            payload = ("binary", left, right, (bd, hash_left, hash_right))
        else:
            result = differ.diff_lines(left.lines, right.lines, self.left_path, self.right_path)
            if self._cancelled or self.isInterruptionRequested():
                return
            payload = ("text", left, right, result)

        self.finished_load.emit(self.generation, payload)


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

# Deeper / distinct colors for the active hunk currently selected
_ACTIVE_COLORS_LIGHT = {
    DiffType.ADDED:   QColor("#a3e9b2"),   # active green bg
    DiffType.REMOVED: QColor("#fbaab2"),   # active red bg
    DiffType.CHANGED: QColor("#ffe082"),   # active yellow bg
}

_ACTIVE_COLORS_DARK = {
    DiffType.ADDED:   QColor(55, 120, 70),   # active dark green bg
    DiffType.REMOVED: QColor(135, 50, 60),   # active dark red bg
    DiffType.CHANGED: QColor(130, 110, 45),  # active dark amber bg
}

# Richer colors for inline character/word differences within changed lines
_INLINE_COLORS_LIGHT = {
    DiffType.ADDED:   QColor("#abf2bc"),
    DiffType.REMOVED: QColor("#fbaab2"),
    DiffType.CHANGED: QColor("#ffd54f"),
}

_INLINE_COLORS_DARK = {
    DiffType.ADDED:   QColor(55, 120, 70),
    DiffType.REMOVED: QColor(135, 50, 60),
    DiffType.CHANGED: QColor(130, 110, 45),
}


# ---------------------------------------------------------------------------
# Diff-aware text editor
# ---------------------------------------------------------------------------

class LineNumberArea(QWidget):
    """Gutter area widget displaying line numbers for DiffEditor."""

    def __init__(self, editor: DiffEditor) -> None:
        super().__init__(editor)
        self._editor_ref: weakref.ReferenceType[DiffEditor] = weakref.ref(editor)

    @property
    def _editor(self) -> Optional[DiffEditor]:
        return self._editor_ref()

    def sizeHint(self) -> QSize:
        editor = self._editor
        return QSize(editor.line_number_area_width() if editor is not None else 0, 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        editor = self._editor
        if editor is not None:
            editor.line_number_area_paint_event(event)


class DiffEditor(QPlainTextEdit):
    """Text editor that highlights diff lines, displays line numbers, and supports editing and hunk replacement."""

    modified_changed = Signal(bool)

    def __init__(self, side: str, parent=None) -> None:
        super().__init__(parent)
        self._side = side  # "left" or "right"
        self.setReadOnly(False)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("Menlo", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self._line_formats: dict[int, QTextCharFormat] = {}
        self._inline_selections: list[QTextEdit.ExtraSelection] = []
        self._modified = False
        self._suppress_modified = False
        self.textChanged.connect(self._on_text_changed)

        # Line number gutter
        self._line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.update_line_number_area_width(0)

    def line_number_area_width(self) -> int:
        digits = max(1, len(str(max(1, self.blockCount()))))
        char_width = self.fontMetrics().horizontalAdvance('9')
        return 8 + char_width * digits + 8

    def update_line_number_area_width(self, new_block_count: int = 0) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy != 0:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(0, rect.y(), self._line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def line_number_area_paint_event(self, event: QPaintEvent) -> None:
        painter = QPainter(self._line_number_area)
        palette = self.palette()
        base_bg = palette.color(self.backgroundRole())
        is_dark = base_bg.lightness() < 128
        if is_dark:
            gutter_bg = palette.color(self.backgroundRole()).lighter(110)
            text_color = palette.color(self.foregroundRole()).darker(140)
        else:
            gutter_bg = palette.color(self.backgroundRole()).darker(105)
            text_color = palette.color(self.foregroundRole()).lighter(160)

        painter.fillRect(event.rect(), gutter_bg)

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        painter.setFont(self.font())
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
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1

    def _is_dark_theme(self) -> bool:
        try:
            from ..core.theme_manager import ThemeManager
            return ThemeManager.instance().is_dark()
        except Exception as exc:  # Falls through to the palette check below.
            logger.debug("ThemeManager dark check failed: %s", exc)
        return self.palette().color(QPalette.ColorRole.Base).lightness() < 128

    def _on_text_changed(self) -> None:
        if self._suppress_modified:
            return
        if not self._modified:
            self._modified = True
            self.modified_changed.emit(True)

    def is_modified(self) -> bool:
        return self._modified

    def set_modified(self, mod: bool) -> None:
        if self._modified != mod:
            self._modified = mod
            self.modified_changed.emit(mod)

    def get_lines(self) -> list[str]:
        return self.toPlainText().split("\n")

    def set_lines(self, lines: list[str], hunks: list[DiffHunk], active_idx: int = -1) -> None:
        """Load lines and apply diff highlighting without setting modified flag.

        _suppress_modified is held for the entire operation — setPlainText can
        post a deferred textChanged event that fires after the suppress window
        closes.  Keeping it active through apply_hunks ensures no stray signal
        marks the editor dirty right after a programmatic load.
        """
        self._suppress_modified = True
        try:
            self.setPlainText("\n".join(lines))
            self.apply_hunks(hunks, active_idx=active_idx)
        finally:
            self._suppress_modified = False
            self.set_modified(False)

    def apply_hunks(self, hunks: list[DiffHunk], active_idx: int = -1) -> None:
        """Apply diff highlighting to the current text, giving active_idx distinct emphasis."""
        self._line_formats.clear()
        self._inline_selections.clear()
        doc = self.document()
        is_dark = self._is_dark_theme()
        normal_colors = _COLORS_DARK if is_dark else _COLORS_LIGHT
        active_colors = _ACTIVE_COLORS_DARK if is_dark else _ACTIVE_COLORS_LIGHT
        inline_colors = _INLINE_COLORS_DARK if is_dark else _INLINE_COLORS_LIGHT

        for idx, hunk in enumerate(hunks):
            if self._side == "left":
                start = hunk.left_start - 1
                end = hunk.left_end - 1
            else:
                start = hunk.right_start - 1
                end = hunk.right_end - 1

            is_active = (idx == active_idx)
            bg = active_colors.get(hunk.diff_type) if is_active else normal_colors.get(hunk.diff_type)
            if bg is None:
                continue

            fmt = QTextCharFormat()
            fmt.setBackground(bg)
            fmt.setProperty(QTextFormat.Property.FullWidthSelection, True)
            if is_active:
                fmt.setFontWeight(QFont.Weight.Bold)

            for line_no in range(start, end + 1):
                block = doc.findBlockByNumber(line_no)
                if not block.isValid():
                    continue
                self._line_formats[line_no] = fmt

            # Inline word/character diff highlighting for changed lines
            if hunk.diff_type == DiffType.CHANGED and hunk.left_lines and hunk.right_lines:
                inline_bg = inline_colors.get(DiffType.CHANGED)
                if inline_bg:
                    inline_fmt = QTextCharFormat()
                    inline_fmt.setBackground(inline_bg)
                    if is_active:
                        inline_fmt.setFontWeight(QFont.Weight.Bold)

                    num_lines = min(len(hunk.left_lines), len(hunk.right_lines))
                    for k in range(num_lines):
                        line_no = (hunk.left_start - 1 + k) if self._side == "left" else (hunk.right_start - 1 + k)
                        block = doc.findBlockByNumber(line_no)
                        if not block.isValid():
                            continue

                        l_str = hunk.left_lines[k]
                        r_str = hunk.right_lines[k]
                        l_ranges, r_ranges = compute_inline_diff(l_str, r_str)
                        ranges = l_ranges if self._side == "left" else r_ranges
                        line_str = l_str if self._side == "left" else r_str

                        u16_offsets: list[int] | None = None
                        if any(ord(c) > 0xFFFF for c in line_str):
                            u16_offsets = [0]
                            off = 0
                            for ch in line_str:
                                off += 2 if ord(ch) > 0xFFFF else 1
                                u16_offsets.append(off)

                        block_pos = block.position()
                        block_max = max(0, block.length() - 1)
                        for char_start, char_end in ranges:
                            if u16_offsets is not None:
                                s_idx = max(0, min(char_start, len(line_str)))
                                e_idx = max(0, min(char_end, len(line_str)))
                                u16_start = u16_offsets[s_idx]
                                u16_end = u16_offsets[e_idx]
                            else:
                                u16_start = char_start
                                u16_end = char_end
                            u16_start = max(0, u16_start)
                            u16_end = min(u16_end, block_max)
                            if u16_start >= block_max or u16_end <= u16_start:
                                continue
                            sel = QTextEdit.ExtraSelection()
                            sel.format = inline_fmt
                            cursor = QTextCursor(doc)
                            cursor.setPosition(block_pos + u16_start)
                            cursor.setPosition(block_pos + u16_end, QTextCursor.MoveMode.KeepAnchor)
                            sel.cursor = cursor
                            self._inline_selections.append(sel)

        self._refresh_extra_selections()

    def replace_hunk(self, start_line: int, end_line: int, replacement_lines: list[str]) -> None:
        """Replace a line range (1-indexed start_line and end_line) with replacement_lines."""
        lines = self.get_lines()
        if start_line > end_line:
            i1 = start_line - 1
            i2 = start_line - 1
        else:
            i1 = start_line - 1
            i2 = end_line
        i1 = max(0, min(len(lines), i1))
        i2 = max(0, min(len(lines), i2))

        new_lines = lines[:i1] + replacement_lines + lines[i2:]

        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText("\n".join(new_lines))
        cursor.endEditBlock()
        self.set_modified(True)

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
        # Overlay inline word diff highlights on top of whole line highlights
        selections.extend(self._inline_selections)
        self.setExtraSelections(selections)

    def clear_highlights(self) -> None:
        """Remove all highlighting."""
        self._line_formats.clear()
        self._inline_selections.clear()
        self.setExtraSelections([])

    def goto_line(self, line_no: int) -> None:
        """Scroll to *line_no* (1-indexed)."""
        block = self.document().findBlockByNumber(line_no - 1)
        if block.isValid():
            cursor = QTextCursor(block)
            self.setTextCursor(cursor)
            self.centerCursor()


# ---------------------------------------------------------------------------
# Main diff dialog
# ---------------------------------------------------------------------------

class DiffViewerDialog(QDialog):
    """Side-by-side file diff viewer with vimdiff-like editing and hunk copying."""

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
        # (BinaryDiffResult, left sha256, right sha256) once in binary comparison mode
        self._binary_info: tuple | None = None

        # File metadata and safety guards
        self._left_encoding = "utf-8"
        self._left_newline = "\n"
        self._left_truncated = False
        self._left_binary = False
        self._left_final_newline = False
        self._left_lossy = False
        self._left_unreadable = False

        self._right_encoding = "utf-8"
        self._right_newline = "\n"
        self._right_truncated = False
        self._right_binary = False
        self._right_final_newline = False
        self._right_lossy = False
        self._right_unreadable = False

        self._read_error_specs: dict[str, ErrorSpec] = {}
        self._load_worker: _DiffLoadWorker | None = None
        self._load_generation: int = 0
        self._is_loading_async: bool = False

        # Guard flags
        self._syncing_vscroll = False
        self._syncing_hscroll = False
        self._navigating_hunk = False

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(600)
        self._debounce_timer.timeout.connect(self._recompare_editors)

        # Guard: suppress debounce re-trigger while we are computing a compare
        # (setExtraSelections can re-emit contentsChanged on some Qt/platform combos)
        self._is_comparing = False

        self.resize(1060, 680)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self._build_ui()
        self._setup_shortcuts()
        self._compare(initial=True)
        self._update_title_and_labels()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("xs"))
        layout.setSpacing(space("xxs"))

        # Toolbar
        self._toolbar = QToolBar()
        self._toolbar.setMovable(False)
        layout.addWidget(self._toolbar)

        # Save actions
        self._btn_save_left = QPushButton()
        self._btn_save_left.setAutoDefault(False)
        self._btn_save_left.clicked.connect(lambda: self._save_file("left"))
        self._toolbar.addWidget(self._btn_save_left)

        self._btn_save_right = QPushButton()
        self._btn_save_right.setAutoDefault(False)
        self._btn_save_right.clicked.connect(lambda: self._save_file("right"))
        self._toolbar.addWidget(self._btn_save_right)

        self._toolbar.addSeparator()

        # Copy hunk actions (vimdiff dp / do)
        self._btn_copy_l2r = QPushButton()
        self._btn_copy_l2r.setAutoDefault(False)
        self._btn_copy_l2r.clicked.connect(self._copy_left_to_right)
        self._toolbar.addWidget(self._btn_copy_l2r)

        self._btn_copy_r2l = QPushButton()
        self._btn_copy_r2l.setAutoDefault(False)
        self._btn_copy_r2l.clicked.connect(self._copy_right_to_left)
        self._toolbar.addWidget(self._btn_copy_r2l)

        self._toolbar.addSeparator()

        self._btn_first = QPushButton()
        self._btn_first.setAutoDefault(False)
        self._btn_first.clicked.connect(self._goto_first_hunk)
        self._toolbar.addWidget(self._btn_first)

        self._btn_prev = QPushButton()
        self._btn_prev.setAutoDefault(False)
        self._btn_prev.clicked.connect(self._goto_prev_hunk)
        self._toolbar.addWidget(self._btn_prev)

        self._btn_next = QPushButton()
        self._btn_next.setAutoDefault(False)
        self._btn_next.clicked.connect(self._goto_next_hunk)
        self._toolbar.addWidget(self._btn_next)

        self._btn_last = QPushButton()
        self._btn_last.setAutoDefault(False)
        self._btn_last.clicked.connect(self._goto_last_hunk)
        self._toolbar.addWidget(self._btn_last)

        self._btn_refresh = QPushButton()
        self._btn_refresh.setAutoDefault(False)
        self._btn_refresh.clicked.connect(self._recompare_editors)
        self._toolbar.addWidget(self._btn_refresh)

        self._toolbar.addSeparator()

        # Options
        self._cb_ws = QCheckBox()
        self._cb_ws.setChecked(self._IGNORE_WS_DEFAULT)
        self._cb_ws.toggled.connect(lambda: self._compare(initial=False))
        self._toolbar.addWidget(self._cb_ws)

        self._cb_case = QCheckBox()
        self._cb_case.setChecked(self._IGNORE_CASE_DEFAULT)
        self._cb_case.toggled.connect(lambda: self._compare(initial=False))
        self._toolbar.addWidget(self._cb_case)

        self._cb_blank = QCheckBox()
        self._cb_blank.setChecked(self._IGNORE_BLANK_DEFAULT)
        self._cb_blank.toggled.connect(lambda: self._compare(initial=False))
        self._toolbar.addWidget(self._cb_blank)

        self._toolbar.addSeparator()

        self._lbl_hunk = QLabel(tr("No differences"))
        self._toolbar.addWidget(self._lbl_hunk)

        # Hidden buttons collapse into a rightmost dropdown on narrow windows.
        self._toolbar_overflow = OverflowController(self._toolbar)

        # Read-error banner (hidden unless a file fails validation/reading)
        self._error_banner = QLabel()
        self._error_banner.setObjectName("DiffErrorBanner")
        self._error_banner.setWordWrap(True)
        self._error_banner.hide()
        self._apply_error_banner_style()
        layout.addWidget(self._error_banner)

        # Splitter with two editors
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self._splitter, 1)

        # Left panel
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self._lbl_left = QLabel(self._left_path)
        self._lbl_left.setStyleSheet("font-weight: bold; padding: 2px;")
        # A long path must not dictate the window's minimum width (narrow screens).
        self._lbl_left.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._lbl_left.setToolTip(self._left_path)
        left_layout.addWidget(self._lbl_left)
        self._editor_left = DiffEditor("left")
        left_layout.addWidget(self._editor_left, 1)
        self._splitter.addWidget(left_panel)

        # Right panel
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self._lbl_right = QLabel(self._right_path)
        self._lbl_right.setStyleSheet("font-weight: bold; padding: 2px;")
        # A long path must not dictate the window's minimum width (narrow screens).
        self._lbl_right.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._lbl_right.setToolTip(self._right_path)
        right_layout.addWidget(self._lbl_right)
        self._editor_right = DiffEditor("right")
        right_layout.addWidget(self._editor_right, 1)
        self._splitter.addWidget(right_panel)

        # Synchronized scrolling with reentrancy guard
        self._editor_left.verticalScrollBar().valueChanged.connect(self._on_left_vscroll)
        self._editor_right.verticalScrollBar().valueChanged.connect(self._on_right_vscroll)
        self._editor_left.horizontalScrollBar().valueChanged.connect(self._on_left_hscroll)
        self._editor_right.horizontalScrollBar().valueChanged.connect(self._on_right_hscroll)

        # Editor modification listeners
        self._editor_left.modified_changed.connect(self._update_title_and_labels)
        self._editor_right.modified_changed.connect(self._update_title_and_labels)
        self._editor_left.textChanged.connect(self._on_editor_text_changed)
        self._editor_right.textChanged.connect(self._on_editor_text_changed)

        # Cursor position listeners for active hunk synchronization
        self._editor_left.cursorPositionChanged.connect(lambda: self._on_cursor_position_changed("left"))
        self._editor_right.cursorPositionChanged.connect(lambda: self._on_cursor_position_changed("right"))

        # Status bar
        self._status = QStatusBar()
        self._status.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(self._status, 0)
        self._status.showMessage(tr("Ready"))

        self._retranslate_toolbar()

    def _retranslate_toolbar(self) -> None:
        self._btn_save_left.setText(tr("💾 Save Left"))
        self._btn_save_right.setText(tr("💾 Save Right"))
        self._btn_copy_l2r.setText(tr("Copy to Right →"))
        self._btn_copy_r2l.setText(tr("← Copy to Left"))
        self._btn_first.setText(tr("⏮ First"))
        self._btn_prev.setText(tr("← Prev"))
        self._btn_next.setText(tr("Next →"))
        self._btn_last.setText(tr("⏭ Last"))
        self._btn_refresh.setText(tr("🔄 Re-compare"))
        self._cb_ws.setText(tr("Ignore &whitespace"))
        self._cb_case.setText(tr("Ignore &case"))
        self._cb_blank.setText(tr("Ignore &blank lines"))
        self._btn_save_left.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Save changes to left file (Ctrl+S when left focused)")))
        self._btn_save_right.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Save changes to right file (Ctrl+S when right focused)")))
        self._btn_copy_l2r.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Copy current difference from left to right (Alt+Right / Ctrl+Alt+Right / Alt+P)")))
        self._btn_copy_r2l.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Copy current difference from right to left (Alt+Left / Ctrl+Alt+Left / Alt+O)")))
        self._btn_first.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("First difference (Ctrl+Home)")))
        self._btn_prev.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Previous difference (Ctrl+Up / Alt+Up)")))
        self._btn_next.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Next difference (Ctrl+Down / Alt+Down)")))
        self._btn_last.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Last difference (Ctrl+End)")))
        self._btn_refresh.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Recalculate differences (F5 / Ctrl+R)")))

    def _apply_error_banner_style(self) -> None:
        tokens = ThemeManager.instance().tokens()
        self._error_banner.setStyleSheet(
            f"background-color: {tokens.surface}; color: {tokens.danger}; "
            f"border: 1px solid {tokens.danger}; border-radius: 4px; padding: 4px 8px;"
        )

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        if getattr(self, "_toolbar_overflow", None) is not None:
            self._toolbar_overflow.retranslate_ui()
        self._retranslate_toolbar()
        self._apply_error_banner_style()
        if self._read_error_specs:
            self._apply_read_error_ui_texts()
        self._lbl_hunk.setText(self._hunk_label_text())
        if self._binary_info is not None:
            self._render_binary_info()
        self._update_title_and_labels()

    def _hunk_label_text(self) -> str:
        """Text for the toolbar hunk indicator derived from the current diff state."""
        if self._is_loading_async:
            return tr("Loading…")
        if self._read_error_specs:
            return tr("Error")
        if self._binary_info is not None:
            bd = self._binary_info[0]
            if bd.identical:
                return tr("Binary files are identical")
            return safe_tr("Binary files differ (first diff at byte offset %d)", bd.first_diff_offset)
        if self._result is None:
            return tr("No differences")
        n = len(self._result.hunks)
        if n == 0:
            return tr("Files are identical")
        idx = self._current_hunk_idx if 0 <= self._current_hunk_idx < n else 0
        return safe_tr("Difference %d of %d", idx + 1, n)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+Home"), self, self._goto_first_hunk)
        QShortcut(QKeySequence("Ctrl+End"), self, self._goto_last_hunk)
        QShortcut(QKeySequence("Alt+Home"), self, self._goto_first_hunk)
        QShortcut(QKeySequence("Alt+End"), self, self._goto_last_hunk)
        QShortcut(QKeySequence("Ctrl+Up"), self, self._goto_prev_hunk)
        QShortcut(QKeySequence("Ctrl+Down"), self, self._goto_next_hunk)
        QShortcut(QKeySequence("Alt+Up"), self, self._goto_prev_hunk)
        QShortcut(QKeySequence("Alt+Down"), self, self._goto_next_hunk)

        # Hunk copying shortcuts (standard + macOS friendly)
        QShortcut(QKeySequence("Alt+Right"), self, self._copy_left_to_right)
        QShortcut(QKeySequence("Ctrl+Alt+Right"), self, self._copy_left_to_right)
        QShortcut(QKeySequence("Alt+Left"), self, self._copy_right_to_left)
        QShortcut(QKeySequence("Ctrl+Alt+Left"), self, self._copy_right_to_left)

        # Vimdiff dp / do
        QShortcut(QKeySequence("Alt+P"), self, self._vim_diffput)
        QShortcut(QKeySequence("Alt+O"), self, self._vim_diffget)

        QShortcut(QKeySequence.StandardKey.Save, self, self._save_active_or_all)
        QShortcut(QKeySequence("F5"), self, self._recompare_editors)
        QShortcut(QKeySequence("Ctrl+R"), self, self._recompare_editors)
        QShortcut(QKeySequence("Escape"), self, self.close)

    # ------------------------------------------------------------------
    # Synchronized Scrolling Handlers
    # ------------------------------------------------------------------

    def _on_left_vscroll(self, val: int) -> None:
        if self._syncing_vscroll:
            return
        self._syncing_vscroll = True
        try:
            self._editor_right.verticalScrollBar().setValue(val)
        finally:
            self._syncing_vscroll = False

    def _on_right_vscroll(self, val: int) -> None:
        if self._syncing_vscroll:
            return
        self._syncing_vscroll = True
        try:
            self._editor_left.verticalScrollBar().setValue(val)
        finally:
            self._syncing_vscroll = False

    def _on_left_hscroll(self, val: int) -> None:
        if self._syncing_hscroll:
            return
        self._syncing_hscroll = True
        try:
            self._editor_right.horizontalScrollBar().setValue(val)
        finally:
            self._syncing_hscroll = False

    def _on_right_hscroll(self, val: int) -> None:
        if self._syncing_hscroll:
            return
        self._syncing_hscroll = True
        try:
            self._editor_left.horizontalScrollBar().setValue(val)
        finally:
            self._syncing_hscroll = False

    # ------------------------------------------------------------------
    # Cursor Position & Active Hunk Sync
    # ------------------------------------------------------------------

    def _on_cursor_position_changed(self, side: str) -> None:
        """When user clicks or moves cursor into a diff hunk, update active hunk index."""
        if self._navigating_hunk or not self._result or not self._result.hunks:
            return
        editor = self._editor_left if side == "left" else self._editor_right
        line = editor.textCursor().blockNumber() + 1

        for idx, hunk in enumerate(self._result.hunks):
            if side == "left":
                h_start = hunk.left_start
                h_end = max(hunk.left_start, hunk.left_end)
            else:
                h_start = hunk.right_start
                h_end = max(hunk.right_start, hunk.right_end)

            if h_start <= line <= h_end:
                if self._current_hunk_idx != idx:
                    self._current_hunk_idx = idx
                    self._lbl_hunk.setText(self._hunk_label_text())
                    self._update_nav_buttons()
                    self._editor_left.apply_hunks(self._result.hunks, active_idx=idx)
                    self._editor_right.apply_hunks(self._result.hunks, active_idx=idx)
                break

    # ------------------------------------------------------------------
    # Comparison
    # ------------------------------------------------------------------

    def _handle_binary_compare(self) -> None:
        """Handle binary files by running BinaryDiffer and disabling text editing/saving."""
        differ = BinaryDiffer()
        bd = differ.compare(self._left_path, self._right_path)
        hash_left = differ.file_hash(self._left_path)
        hash_right = differ.file_hash(self._right_path)
        self._binary_info = (bd, hash_left, hash_right)

        msg = self._hunk_label_text()
        self._lbl_hunk.setText(msg)
        self._status.showMessage(msg)
        self._render_binary_info()
        self._editor_left.setReadOnly(True)
        self._editor_right.setReadOnly(True)
        self._current_hunk_idx = -1
        self._update_nav_buttons()
        self._update_save_buttons()

    def _render_binary_info(self) -> None:
        """Fill both editors with the (translated) read-only binary summary."""
        bd, hash_left, hash_right = self._binary_info
        info_left = [
            tr("=== BINARY FILE (READ-ONLY) ==="),
            "",
            safe_tr("Path: %s", self._left_path),
            safe_tr("Size: %s bytes", f"{bd.left_size:,}"),
            safe_tr("SHA-256: %s", hash_left),
            "",
            tr("Binary comparison mode: editing and merging disabled."),
        ]
        info_right = [
            tr("=== BINARY FILE (READ-ONLY) ==="),
            "",
            safe_tr("Path: %s", self._right_path),
            safe_tr("Size: %s bytes", f"{bd.right_size:,}"),
            safe_tr("SHA-256: %s", hash_right),
            "",
            tr("Binary comparison mode: editing and merging disabled."),
        ]

        self._editor_left.set_lines(info_left, [])
        self._editor_right.set_lines(info_right, [])

    def _handle_truncated_warning(self) -> None:
        """Lock truncated files to read-only to prevent destructive overwriting of remainder."""
        parts = []
        lossy_parts = []
        for truncated, lossy, editor, path in (
            (self._left_truncated, self._left_lossy, self._editor_left, self._left_path),
            (self._right_truncated, self._right_lossy, self._editor_right, self._right_path),
        ):
            if not truncated:
                continue
            editor.setReadOnly(True)
            (lossy_parts if lossy else parts).append(os.path.basename(path))

        messages = []
        if parts:
            messages.append(
                safe_tr("Warning: %s exceeded line/size limit. Read-only protection enabled.", ", ".join(parts)))
        if lossy_parts:
            messages.append(safe_tr(
                "Warning: %s contains bytes that cannot be decoded. Read-only protection enabled.",
                ", ".join(lossy_parts)))
        self._status.showMessage(" ".join(messages), 10000)

    def _retire_load_worker(self) -> None:
        worker = getattr(self, "_load_worker", None)
        if worker is None:
            return
        self._load_worker = None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                worker.finished_load.disconnect(self._on_async_load_finished)
            except (RuntimeError, TypeError):
                pass
        if isinstance(worker, QThread) and worker.parent() is not None:
            worker.setParent(None)
        worker.cancel()
        retire_cancelled_thread(worker, 200)

    def _apply_read_error_ui_texts(self) -> None:
        formatted = {side: _format_read_error(spec) for side, spec in self._read_error_specs.items()}
        combined = "\n".join(formatted.values())
        self._apply_error_banner_style()
        self._error_banner.setText(combined)
        self._error_banner.show()
        self._lbl_hunk.setText(self._hunk_label_text())
        self._status.showMessage(" | ".join(formatted.values()))
        if "left" in formatted:
            self._editor_left.set_lines([formatted["left"]], [])
        if "right" in formatted:
            self._editor_right.set_lines([formatted["right"]], [])

    def _apply_read_error_state(self) -> None:
        self._is_loading_async = False
        self._result = None
        self._binary_info = None
        self._hunk_positions.clear()
        self._current_hunk_idx = -1
        self._editor_left.setReadOnly(True)
        self._editor_right.setReadOnly(True)
        if "left" not in self._read_error_specs:
            self._editor_left.set_lines([], [])
        if "right" not in self._read_error_specs:
            self._editor_right.set_lines([], [])
        self._apply_read_error_ui_texts()
        self._update_nav_buttons()
        self._update_save_buttons()

    def _store_loaded_file_metadata(self, left: TextFileContent, right: TextFileContent) -> None:
        self._left_encoding, self._left_newline = left.encoding, left.newline
        self._left_binary, self._left_final_newline = left.is_binary, left.final_newline
        self._left_lossy = left.lossy
        # A lossy decode gets the same read-only protection as a truncated load
        self._left_truncated = left.is_truncated or left.lossy
        self._right_encoding, self._right_newline = right.encoding, right.newline
        self._right_binary, self._right_final_newline = right.is_binary, right.final_newline
        self._right_lossy = right.lossy
        self._right_truncated = right.is_truncated or right.lossy

    def _finish_text_diff(
        self,
        result: TextDiffResult,
        *,
        initial: bool = False,
        preserve_near_line: tuple[int, str] | None = None,
    ) -> None:
        self._result = result
        self._hunk_positions = [h.left_start for h in self._result.hunks]

        n = len(self._result.hunks)
        if n == 0:
            self._current_hunk_idx = -1
            self._lbl_hunk.setText(tr("Files are identical"))
            self._status.showMessage(tr("No differences found"))
            self._editor_left.apply_hunks([], active_idx=-1)
            self._editor_right.apply_hunks([], active_idx=-1)
        else:
            if preserve_near_line is not None:
                target_line, target_side = preserve_near_line
                best_idx = 0
                min_dist = float("inf")
                for idx, h in enumerate(self._result.hunks):
                    ref_line = h.left_start if target_side == "left" else h.right_start
                    dist = abs(ref_line - target_line)
                    if dist < min_dist:
                        min_dist = dist
                        best_idx = idx
                self._current_hunk_idx = best_idx
            elif self._current_hunk_idx < 0 or self._current_hunk_idx >= n:
                self._current_hunk_idx = 0

            self._lbl_hunk.setText(self._hunk_label_text())
            self._status.showMessage(
                safe_tr("Left: %d lines  |  Right: %d lines  |  %d differences", self._result.total_left_lines, self._result.total_right_lines, n))

            self._editor_left.apply_hunks(self._result.hunks, active_idx=self._current_hunk_idx)
            self._editor_right.apply_hunks(self._result.hunks, active_idx=self._current_hunk_idx)

            if initial:
                self._show_current_hunk()

        self._update_nav_buttons()
        self._update_save_buttons()

    def _on_async_load_finished(self, generation: int, payload: object) -> None:
        if generation != self._load_generation:
            return
        self._is_loading_async = False
        self._load_worker = None
        if not isinstance(payload, tuple) or len(payload) != 4:
            return
        kind, left, right, extra = payload
        self._is_comparing = True
        try:
            self._store_loaded_file_metadata(left, right)
            if kind == "binary":
                self._binary_info = extra
                msg = self._hunk_label_text()
                self._lbl_hunk.setText(msg)
                self._status.showMessage(msg)
                self._render_binary_info()
                self._editor_left.setReadOnly(True)
                self._editor_right.setReadOnly(True)
                self._current_hunk_idx = -1
                self._update_nav_buttons()
                self._update_save_buttons()
                return

            self._editor_left.setReadOnly(self._left_truncated)
            self._editor_right.setReadOnly(self._right_truncated)
            if self._left_truncated or self._right_truncated:
                self._handle_truncated_warning()
            self._editor_left.set_lines(left.lines, [])
            self._editor_right.set_lines(right.lines, [])
            self._finish_text_diff(extra, initial=True)
        finally:
            self._is_comparing = False

    def _compare(self, initial: bool = False, preserve_near_line: tuple[int, str] | None = None) -> None:
        """Run the diff and update the display."""
        # Stop any pending debounce so we don't re-enter _compare recursively
        # when apply_hunks/setExtraSelections fires textChanged on some Qt platforms.
        if hasattr(self, "_debounce_timer"):
            self._debounce_timer.stop()
        self._is_comparing = True
        try:
            self._compare_inner(initial=initial, preserve_near_line=preserve_near_line)
        finally:
            self._is_comparing = False

    def _compare_inner(self, initial: bool = False, preserve_near_line: tuple[int, str] | None = None) -> None:
        """Internal diff logic; always called with _is_comparing=True."""
        if not initial:
            if self._read_error_specs:
                self._apply_read_error_state()
                return
            if self._is_loading_async:
                return

        differ = TextDiffer(
            ignore_whitespace=self._cb_ws.isChecked(),
            ignore_case=self._cb_case.isChecked(),
            ignore_blank=self._cb_blank.isChecked(),
        )

        if initial:
            self._read_error_specs.clear()
            self._left_unreadable = False
            self._right_unreadable = False
            self._error_banner.hide()
            self._error_banner.setText("")

            left_ok, left_size, left_err_spec = _validate_readable_regular_file(self._left_path)
            right_ok, right_size, right_err_spec = _validate_readable_regular_file(self._right_path)
            if not left_ok and left_err_spec is not None:
                self._read_error_specs["left"] = left_err_spec
                self._left_unreadable = True
            if not right_ok and right_err_spec is not None:
                self._read_error_specs["right"] = right_err_spec
                self._right_unreadable = True
            if self._read_error_specs:
                self._apply_read_error_state()
                return

            read_unpatched = getattr(TextDiffer.read_file_info, "__func__", TextDiffer.read_file_info) is _ORIG_READ_FILE_INFO
            if read_unpatched and max(left_size, right_size) > _ASYNC_DIFF_THRESHOLD:
                self._retire_load_worker()
                self._load_generation += 1
                self._is_loading_async = True
                self._result = None
                self._binary_info = None
                self._editor_left.setReadOnly(True)
                self._editor_right.setReadOnly(True)
                self._editor_left.set_lines([], [])
                self._editor_right.set_lines([], [])
                self._lbl_hunk.setText(self._hunk_label_text())
                self._status.showMessage(tr("Loading…"))
                self._update_nav_buttons()
                self._update_save_buttons()
                worker = _DiffLoadWorker(
                    self._load_generation,
                    self._left_path,
                    self._right_path,
                    self._cb_ws.isChecked(),
                    self._cb_case.isChecked(),
                    self._cb_blank.isChecked(),
                )
                worker.finished_load.connect(self._on_async_load_finished)
                self._load_worker = worker
                worker.start()
                return

            left = differ.read_file_info(self._left_path)
            right = differ.read_file_info(self._right_path)
            if read_unpatched:
                if left_size > 0 and not left.lines and not left.is_binary and not left.is_truncated:
                    self._read_error_specs["left"] = ("read_error", (os.path.basename(self._left_path) or self._left_path,))
                    self._left_unreadable = True
                if right_size > 0 and not right.lines and not right.is_binary and not right.is_truncated:
                    self._read_error_specs["right"] = ("read_error", (os.path.basename(self._right_path) or self._right_path,))
                    self._right_unreadable = True
                if self._read_error_specs:
                    self._apply_read_error_state()
                    return

            left_lines, right_lines = left.lines, right.lines
            self._store_loaded_file_metadata(left, right)

            if self._left_binary or self._right_binary:
                self._handle_binary_compare()
                return

            if self._left_truncated or self._right_truncated:
                self._handle_truncated_warning()

            self._editor_left.set_lines(left_lines, [])
            self._editor_right.set_lines(right_lines, [])
        else:
            left_lines = self._editor_left.get_lines()
            right_lines = self._editor_right.get_lines()

        result = differ.diff_lines(left_lines, right_lines, self._left_path, self._right_path)
        self._finish_text_diff(result, initial=initial, preserve_near_line=preserve_near_line)

    def _on_editor_text_changed(self) -> None:
        """Triggered on text edit; restarts the debounce timer for re-diff."""
        if not getattr(self, "_debounce_timer", None):
            return
        if getattr(self._editor_left, "_suppress_modified", False) or getattr(self._editor_right, "_suppress_modified", False):
            return
        # Suppress spurious re-triggers from setExtraSelections / hunk navigation
        if getattr(self, "_is_comparing", False) or getattr(self, "_navigating_hunk", False):
            return
        self._debounce_timer.start()

    def _recompare_editors(self) -> None:
        """Re-run diff on current in-memory text without reloading from disk, preserving position."""
        focused_left = self._editor_left.hasFocus()
        target_editor = self._editor_left if focused_left else self._editor_right
        saved_line = target_editor.textCursor().blockNumber() + 1
        saved_side = "left" if focused_left else "right"
        self._compare(initial=False, preserve_near_line=(saved_line, saved_side))

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def _goto_first_hunk(self) -> None:
        if not self._result or not self._result.hunks:
            return
        self._current_hunk_idx = 0
        self._show_current_hunk()

    def _goto_last_hunk(self) -> None:
        if not self._result or not self._result.hunks:
            return
        self._current_hunk_idx = len(self._result.hunks) - 1
        self._show_current_hunk()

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
        if not self._result or self._current_hunk_idx < 0 or self._current_hunk_idx >= len(self._result.hunks):
            return
        self._navigating_hunk = True
        try:
            hunk = self._result.hunks[self._current_hunk_idx]
            self._editor_left.goto_line(hunk.left_start)
            self._editor_right.goto_line(hunk.right_start)
            self._lbl_hunk.setText(self._hunk_label_text())
            self._update_nav_buttons()
            self._editor_left.apply_hunks(self._result.hunks, active_idx=self._current_hunk_idx)
            self._editor_right.apply_hunks(self._result.hunks, active_idx=self._current_hunk_idx)
        finally:
            self._navigating_hunk = False

    def _update_nav_buttons(self) -> None:
        blocked = bool(self._read_error_specs) or self._is_loading_async
        has_hunks = (not blocked) and bool(self._result and self._result.hunks)
        self._btn_first.setEnabled(has_hunks)
        self._btn_prev.setEnabled(has_hunks)
        self._btn_next.setEnabled(has_hunks)
        self._btn_last.setEnabled(has_hunks)
        has_active_hunk = has_hunks and (0 <= self._current_hunk_idx < len(self._result.hunks))
        can_copy_l2r = has_active_hunk and not self._right_truncated and not self._right_binary and not self._right_unreadable
        can_copy_r2l = has_active_hunk and not self._left_truncated and not self._left_binary and not self._left_unreadable
        self._btn_copy_l2r.setEnabled(can_copy_l2r)
        self._btn_copy_r2l.setEnabled(can_copy_r2l)

    def _update_save_buttons(self) -> None:
        can_save_left = (
            not self._is_loading_async
            and not self._left_unreadable
            and self._editor_left.is_modified()
            and not self._left_truncated
            and not self._left_binary
        )
        can_save_right = (
            not self._is_loading_async
            and not self._right_unreadable
            and self._editor_right.is_modified()
            and not self._right_truncated
            and not self._right_binary
        )
        self._btn_save_left.setEnabled(can_save_left)
        self._btn_save_right.setEnabled(can_save_right)

    def _update_title_and_labels(self) -> None:
        left_name = os.path.basename(self._left_path)
        right_name = os.path.basename(self._right_path)
        left_mod = self._editor_left.is_modified()
        right_mod = self._editor_right.is_modified()

        left_disp = f"{left_name} *" if left_mod else left_name
        right_disp = f"{right_name} *" if right_mod else right_name

        self.setWindowTitle(safe_tr("Compare — %s ↔ %s", left_disp, right_disp))
        self._lbl_left.setText(f"{self._left_path} *" if left_mod else self._left_path)
        self._lbl_right.setText(f"{self._right_path} *" if right_mod else self._right_path)
        self._update_save_buttons()

    # ------------------------------------------------------------------
    # Hunk Copying (vimdiff dp / do)
    # ------------------------------------------------------------------

    def _copy_left_to_right(self) -> None:
        """Copy current diff hunk from left editor to right editor (dp / diffput)."""
        if self._is_loading_async or self._read_error_specs:
            return
        if self._right_truncated or self._right_binary or self._right_unreadable:
            self._status.showMessage(tr("Cannot modify right file: read-only protection active"), 3000)
            return
        if not self._result or not self._result.hunks or self._current_hunk_idx < 0:
            return
        hunk = self._result.hunks[self._current_hunk_idx]
        l_lines = self._editor_left.get_lines()
        if hunk.left_start > hunk.left_end:
            src_lines: list[str] = []
        else:
            src_lines = l_lines[hunk.left_start - 1 : hunk.left_end]

        self._editor_right.replace_hunk(hunk.right_start, hunk.right_end, src_lines)
        # _compare() will stop the debounce timer at its entry before doing work
        self._compare(initial=False, preserve_near_line=(hunk.left_start, "left"))
        if self._result and self._result.hunks:
            self._show_current_hunk()

    def _copy_right_to_left(self) -> None:
        """Copy current diff hunk from right editor to left editor (do / diffget)."""
        if self._is_loading_async or self._read_error_specs:
            return
        if self._left_truncated or self._left_binary or self._left_unreadable:
            self._status.showMessage(tr("Cannot modify left file: read-only protection active"), 3000)
            return
        if not self._result or not self._result.hunks or self._current_hunk_idx < 0:
            return
        hunk = self._result.hunks[self._current_hunk_idx]
        r_lines = self._editor_right.get_lines()
        if hunk.right_start > hunk.right_end:
            src_lines: list[str] = []
        else:
            src_lines = r_lines[hunk.right_start - 1 : hunk.right_end]

        self._editor_left.replace_hunk(hunk.left_start, hunk.left_end, src_lines)
        # _compare() will stop the debounce timer at its entry before doing work
        self._compare(initial=False, preserve_near_line=(hunk.right_start, "right"))
        if self._result and self._result.hunks:
            self._show_current_hunk()

    def _vim_diffput(self) -> None:
        """Vimdiff 'dp': put difference from focused editor to the other editor."""
        if self._editor_right.hasFocus():
            self._copy_right_to_left()
        else:
            self._copy_left_to_right()

    def _vim_diffget(self) -> None:
        """Vimdiff 'do': obtain difference from the other editor into focused editor."""
        if self._editor_right.hasFocus():
            self._copy_left_to_right()
        else:
            self._copy_right_to_left()

    # ------------------------------------------------------------------
    # Saving & Exit Protection
    # ------------------------------------------------------------------

    def _save_file(self, side: str) -> bool:
        """Save editor content to file on disk with encoding and CRLF preservation."""
        if side == "left":
            path = self._left_path
            editor = self._editor_left
            is_trunc = self._left_truncated
            is_bin = self._left_binary
            is_unreadable = self._left_unreadable
            encoding = self._left_encoding
            newline = self._left_newline
            final_newline = self._left_final_newline
            is_lossy = self._left_lossy
        else:
            path = self._right_path
            editor = self._editor_right
            is_trunc = self._right_truncated
            is_bin = self._right_binary
            is_unreadable = self._right_unreadable
            encoding = self._right_encoding
            newline = self._right_newline
            final_newline = self._right_final_newline
            is_lossy = self._right_lossy

        if is_unreadable:
            err_spec = self._read_error_specs.get(side)
            msg = _format_read_error(err_spec) if err_spec else safe_tr("Error reading file: %s", path)
            QMessageBox.warning(self, tr("Save Blocked"), msg)
            return False

        if is_bin:
            QMessageBox.warning(self, tr("Save Blocked"), tr("Cannot save binary file."))
            return False

        if is_lossy:
            QMessageBox.warning(
                self, tr("Save Blocked"),
                safe_tr("'%s' contains bytes that cannot be decoded as %s. "
                        "Saving is blocked to prevent data loss.", os.path.basename(path), encoding))
            return False

        if is_trunc:
            QMessageBox.warning(
                self, tr("Save Blocked"),
                tr("File was truncated when loaded. Saving is blocked to prevent data loss."))
            return False

        if not editor.is_modified():
            return True

        content = editor.toPlainText().replace("\r\n", "\n").replace("\r", "\n")
        if final_newline and content:
            content += "\n"
        if newline != "\n":
            content = content.replace("\n", newline)

        try:
            atomic_write_text(path, content, encoding)
            editor.set_modified(False)
            self._update_title_and_labels()
            self._status.showMessage(safe_tr("Saved %s", os.path.basename(path)), 3000)
            return True
        except Exception as exc:
            QMessageBox.critical(
                self, tr("Save Error"),
                safe_tr("Failed to save file '%s':\n%s", path, str(exc)))
            return False

    def _save_active_or_all(self) -> None:
        """Save the focused editor, or both if neither has focus."""
        if self._editor_left.hasFocus():
            self._save_file("left")
        elif self._editor_right.hasFocus():
            self._save_file("right")
        else:
            if self._editor_left.is_modified():
                self._save_file("left")
            if self._editor_right.is_modified():
                self._save_file("right")

    def closeEvent(self, event: QCloseEvent) -> None:
        """Prompt to save unsaved changes before closing."""
        # Always stop the debounce timer first so it cannot fire after the dialog
        # is destroyed (would crash or hang the test/event-loop on macOS x86).
        if hasattr(self, "_debounce_timer"):
            self._debounce_timer.stop()

        left_mod = self._editor_left.is_modified()
        right_mod = self._editor_right.is_modified()
        if left_mod or right_mod:
            names = []
            if left_mod:
                names.append(os.path.basename(self._left_path))
            if right_mod:
                names.append(os.path.basename(self._right_path))
            file_str = ", ".join(names)

            reply = QMessageBox.question(
                self,
                tr("Unsaved Changes"),
                safe_tr("Save changes to %s before closing?", file_str),
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if reply == QMessageBox.StandardButton.Save:
                saved = True
                if left_mod:
                    saved = saved and self._save_file("left")
                if right_mod:
                    saved = saved and self._save_file("right")
                if not saved:
                    event.ignore()
                    return
                event.accept()
            elif reply == QMessageBox.StandardButton.Discard:
                event.accept()
            else:
                event.ignore()
                return
        else:
            event.accept()

        if event.isAccepted():
            self._load_generation += 1
            self._retire_load_worker()
            self._result = None
            self._hunk_positions.clear()
            self._editor_left._suppress_modified = True
            self._editor_right._suppress_modified = True
            try:
                self._editor_left.clear()
                self._editor_right.clear()
            finally:
                self._editor_left.set_modified(False)
                self._editor_right.set_modified(False)
                self._editor_left._suppress_modified = False
                self._editor_right._suppress_modified = False
            # editor.clear() emits textChanged which re-arms the debounce timer;
            # stop it again so no dangling callbacks fire after the dialog is gone.
            if hasattr(self, "_debounce_timer"):
                self._debounce_timer.stop()
            from PySide6.QtWidgets import QApplication
            from atbcmder.core.memory_reclaim import ReclaimReason, get_memory_reclaim_coordinator
            app = QApplication.instance()
            if isinstance(app, QApplication):
                get_memory_reclaim_coordinator(app).request_reclaim(ReclaimReason.VIEWER_CLOSED)

    def reject(self) -> None:
        self._load_generation += 1
        self._retire_load_worker()
        super().reject()
