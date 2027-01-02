"""BytecodePanel — instruction listings of compiled Python files and pickles."""
from __future__ import annotations

import os
from typing import Iterator

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr

from .base_panel import ViewerCapabilities
from .bytecode_reader import MAX_PYC_BYTES, Listing, read_pickle, read_pyc
from .code_pane import CodePane
from .fact_card import CardArea, Fact
from .panel_job import JobContext
from .structured_panel import StructuredPanel, ViewerFileError
from .viewer_palette import ViewerPalette


class BytecodePanel(StructuredPanel):
    """A static listing: the file is neither imported, unpickled nor executed."""

    SUPPORTED_EXTENSIONS = frozenset({".pyc", ".pkl", ".pickle"})
    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS | ViewerCapabilities.ZOOM

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        self.cards = CardArea(1, self.splitter)
        self.pane = CodePane(self.splitter)
        self.code_viewer = self.pane.viewer
        self.search_bar = self.pane.search_bar
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([150, 450])
        layout.addWidget(self.splitter)

    def read_file(self, ctx: JobContext, filepath: str) -> Listing:
        size = os.path.getsize(filepath)
        with open(filepath, "rb") as stream:
            if filepath.lower().endswith(".pyc"):
                if size > MAX_PYC_BYTES:
                    raise ViewerFileError(tr("File too large"))
                return read_pyc(stream.read(), ctx)
            return read_pickle(stream, size, ctx)

    def show_result(self, result: Listing) -> None:
        self.cards.set_card(0, os.path.basename(self.filepath), [Fact(label, value) for label, value in result.facts])
        if self.pane.text() != result.text:
            self.pane.set_text(result.text)
        self.show_banner("\n".join(result.notes))

    def clear_content(self) -> None:
        self.cards.clear_cards()
        self.pane.set_text("")

    def zoom_in(self) -> None:
        self.code_viewer.zoom_in()

    def zoom_out(self) -> None:
        self.code_viewer.zoom_out()

    def reset_zoom(self) -> None:
        self.code_viewer.zoom_reset()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.cards.apply_palette(pal)
        self.pane.apply_palette(pal)

    def text_parts(self) -> Iterator[str]:
        yield self.pane.text()

    def retranslate_ui(self) -> None:
        self.pane.retranslate_ui()
        super().retranslate_ui()
