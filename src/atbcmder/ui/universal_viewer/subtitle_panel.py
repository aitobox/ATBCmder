"""SubtitlePanel — the lines of a subtitle file with their times as a searchable table."""
from __future__ import annotations

from typing import Iterator

from PySide6.QtWidgets import QCheckBox, QVBoxLayout, QWidget

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import space

from .base_panel import ViewerCapabilities
from .panel_job import JobContext
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, read_text_file
from .subtitle_reader import Cue, format_time, read_subtitles
from .viewer_palette import ViewerPalette


def _one_line(text: str) -> str:
    return " ⏎ ".join(part.strip() for part in text.replace("\\N", "\n").split("\n"))


class SubtitlePanel(StructuredPanel):
    """One row for each line, without formatting unless the user asks for it."""

    SUPPORTED_EXTENSIONS = frozenset({".srt", ".vtt", ".ass", ".ssa"})
    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.SUBTITLE]
    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.EDIT_HANDOFF

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.chk_formatting = QCheckBox(content)
        self.chk_formatting.setContentsMargins(space("md"), 0, 0, 0)
        self.chk_formatting.toggled.connect(self._show_cues)
        self.table = RecordTable([
            Column(lambda: "#", numeric=True),
            Column(lambda: tr("Start"), text=format_time, mono=True),
            Column(lambda: tr("End"), text=format_time, mono=True),
            Column(lambda: tr("Duration"), text=lambda value: f"{value:.3f} s", numeric=True),
            Column(lambda: tr("Speaker / Style")),
            Column(lambda: tr("Text"), text=_one_line, stretch=True),
        ], content)
        self.filter_edit = self.table.filter_edit
        layout.addWidget(self.chk_formatting)
        layout.addWidget(self.table, 1)

    def read_file(self, ctx: JobContext, filepath: str) -> list[Cue]:
        return read_subtitles(read_text_file(ctx, filepath, self.MAX_RENDER_SIZE), check=ctx.check)

    def show_result(self, result: list[Cue]) -> None:
        self._show_cues()

    def _show_cues(self, _checked: bool = False) -> None:
        cues: list[Cue] = self._result or []
        current = self.table.view.currentIndex()
        selected = self.table.model.source_row(current.row()) if current.isValid() else -1
        formatted = self.chk_formatting.isChecked()
        self.table.set_rows([
            (number, cue.start, cue.end, cue.end - cue.start, cue.speaker, cue.text if formatted else cue.plain)
            for number, cue in enumerate(cues, 1)
        ])
        if 0 <= selected < len(cues):
            self.table.select_source_row(selected)

    def clear_content(self) -> None:
        self.table.set_rows([])

    def text_parts(self) -> Iterator[str]:
        """What is said, without times and formatting."""
        yield "\n".join(cue.plain for cue in self._result or [] if cue.plain)

    def show_search_bar(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.table.apply_theme()
        self.chk_formatting.setStyleSheet(f"QCheckBox {{ color: {pal.body_fg}; padding: {space('sm')}px; }}")

    def focus_content(self) -> None:
        self.table.view.setFocus()

    def retranslate_ui(self) -> None:
        self.chk_formatting.setText(tr("Show Formatting Tags"))
        self.table.retranslate_ui()
        super().retranslate_ui()
