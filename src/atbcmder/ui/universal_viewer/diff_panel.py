"""DiffPanel — a unified diff or git patch with its files listed next to it."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QToolButton, QVBoxLayout, QWidget

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import insets, space
from atbcmder.utils.encoding_utils import detect_text_encoding

from . import diff_parser
from .base_panel import ViewerCapabilities
from .code_pane import CodePane
from .code_viewer import CodeViewerWidget
from .diff_parser import DiffFile, ParsedDiff, parse_diff
from .panel_job import JobContext
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel
from .viewer_palette import ViewerPalette, mix


@dataclass
class _Patch:
    text: str
    diff: ParsedDiff


def _status_text(status: object) -> str:
    return {
        "modified": tr("Modified"),
        "added": tr("Added"),
        "deleted": tr("Deleted"),
        "renamed": tr("Renamed"),
        "copied": tr("Copied"),
        "mode": tr("Permissions"),
    }.get(str(status), str(status))


class DiffView(CodeViewerWidget):
    """Code view that paints added, removed and header lines over the full width.

    The colours come from one byte per line and are painted for visible lines only, so a
    patch with a million lines needs no text formatting.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.kinds = bytearray()
        self._colors: dict[int, QColor] = {}

    def set_palette(self, pal: ViewerPalette) -> None:
        background = pal.canvas_bg
        self._colors = {
            diff_parser.ADDED: QColor(mix(pal.success_fg, background, 0.18)),
            diff_parser.REMOVED: QColor(mix(pal.err_fg, background, 0.18)),
            diff_parser.HUNK: QColor(mix(pal.accent, background, 0.14)),
            diff_parser.HEADER: QColor(pal.table_alt),
        }
        self.viewport().update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self.viewport())
        block = self.firstVisibleBlock()
        offset = self.contentOffset()
        width = self.viewport().width()
        while block.isValid():
            rect = self.blockBoundingGeometry(block).translated(offset)
            if rect.top() > event.rect().bottom():
                break
            number = block.blockNumber()
            color = self._colors.get(self.kinds[number]) if number < len(self.kinds) else None
            if color is not None:
                painter.fillRect(QRect(0, round(rect.top()), width, round(rect.height())), color)
            block = block.next()
        painter.end()
        super().paintEvent(event)


class DiffPanel(StructuredPanel):
    """File list with +N/−M counts on the left, the coloured patch on the right."""

    SUPPORTED_EXTENSIONS = frozenset({".diff", ".patch"})
    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.DIFF]
    CAPABILITIES = (ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS
                    | ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF)

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.header = QWidget(content)
        header_row = QHBoxLayout(self.header)
        header_row.setContentsMargins(*insets("lg", "sm"))
        header_row.setSpacing(space("md"))
        self.summary = QLabel(self.header)
        header_row.addWidget(self.summary, 1)
        self.previous_button = QToolButton(self.header)
        self.previous_button.setArrowType(Qt.ArrowType.UpArrow)
        self.previous_button.clicked.connect(lambda: self.step_hunk(-1))
        self.next_button = QToolButton(self.header)
        self.next_button.setArrowType(Qt.ArrowType.DownArrow)
        self.next_button.clicked.connect(lambda: self.step_hunk(1))
        header_row.addWidget(self.previous_button)
        header_row.addWidget(self.next_button)
        layout.addWidget(self.header)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, content)
        self.files = RecordTable([
            Column(lambda: tr("File"), stretch=True),
            Column(lambda: "+", numeric=True, color=lambda value: "success_fg" if value else "secondary_fg"),
            Column(lambda: "−", numeric=True, color=lambda value: "err_fg" if value else "secondary_fg"),
            Column(lambda: tr("Status"), text=_status_text),
        ], self.splitter)
        self.files.view.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.files.current_changed.connect(self._jump_to_file)
        self.view = DiffView()
        self.pane = CodePane(self.splitter, viewer=self.view)
        self.search_bar = self.pane.search_bar
        self.code_viewer = self.view
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([300, 600])
        layout.addWidget(self.splitter, 1)

    # -- loading -----------------------------------------------------------

    def read_file(self, ctx: JobContext, filepath: str) -> _Patch:
        if os.path.getsize(filepath) > self.MAX_RENDER_SIZE:
            raise OSError(tr("File too large"))
        with open(filepath, "rb") as handle:
            raw = handle.read(self.MAX_RENDER_SIZE)
        codec, _label = detect_text_encoding(raw)
        ctx.check()
        text = raw.decode(codec, "replace").replace("\r\n", "\n").replace("\r", "\n")
        # These separators would start a line in Qt but not in the parser.
        text = text.translate({0x2028: " ", 0x2029: " "})
        return _Patch(text, parse_diff(text))

    def show_result(self, result: _Patch) -> None:
        diff = result.diff
        self.view.kinds = diff.kinds
        if self.view.document().characterCount() <= 1:
            self.pane.set_text(result.text)
        self.files.set_rows([(self._name(item), item.added, item.removed, item.status) for item in diff.files])
        self.files.setVisible(len(diff.files) > 1)
        self.summary.setText(f"{tr('Files')}: {len(diff.files):,}   +{diff.added:,}   −{diff.removed:,}")
        self.show_banner("" if diff.files else tr("No changed files were recognized in this patch."))

    @staticmethod
    def _name(item: DiffFile) -> str:
        name = f"{item.old} → {item.new}" if item.status in ("renamed", "copied") else item.path
        return f"{name} ({tr('Binary')})" if item.binary else name

    def clear_content(self) -> None:
        self.view.kinds = bytearray()
        self.pane.set_text("")
        self.files.set_rows([])
        self.summary.setText("")

    # -- navigation --------------------------------------------------------

    def _jump_to_file(self, position: int) -> None:
        if position >= 0 and isinstance(self._result, _Patch):
            self._show_line(self._result.diff.files[position].line)

    def step_hunk(self, direction: int) -> None:
        """Move to the next (1) or previous (-1) hunk."""
        if not isinstance(self._result, _Patch):
            return
        here = self.view.textCursor().blockNumber()
        hunks = [line for item in self._result.diff.files for line in item.hunks]
        later = [line for line in hunks if (line > here if direction > 0 else line < here)]
        if later:
            self._show_line(later[0] if direction > 0 else later[-1])

    def _show_line(self, line: int) -> None:
        block = self.view.document().findBlockByNumber(line)
        if block.isValid():
            self.view.setTextCursor(QTextCursor(block))
            self.view.verticalScrollBar().setValue(block.firstLineNumber())

    def handle_key_event(self, event: QKeyEvent) -> bool:
        step = {Qt.Key.Key_BracketRight: 1, Qt.Key.Key_BracketLeft: -1}.get(Qt.Key(event.key()))
        if step is None or event.modifiers():
            return False
        self.step_hunk(step)
        return True

    def zoom_in(self) -> None:
        self.view.zoom_in()

    def zoom_out(self) -> None:
        self.view.zoom_out()

    def reset_zoom(self) -> None:
        self.view.zoom_reset()

    # -- appearance --------------------------------------------------------

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.header.setStyleSheet(f"background: {pal.header_bg}; color: {pal.body_fg};")
        self.pane.apply_palette(pal)
        self.view.set_palette(pal)
        self.files.apply_theme()

    def focus_content(self) -> None:
        self.view.setFocus()

    def retranslate_ui(self) -> None:
        self.previous_button.setToolTip(tr("Previous Difference") + " ([)")
        self.next_button.setToolTip(tr("Next Difference") + " (])")
        self.previous_button.setAccessibleName(tr("Previous Difference"))
        self.next_button.setAccessibleName(tr("Next Difference"))
        self.pane.retranslate_ui()
        self.files.retranslate_ui()
        super().retranslate_ui()
