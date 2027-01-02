"""ModelHeaderPanel — tensors and hyperparameters of ``.safetensors`` and ``.gguf`` files."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QSplitter, QTabWidget, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr

from .array_panel import shape_text
from .base_panel import ViewerCapabilities
from .fact_card import CardArea, Fact
from .model_header_reader import ModelHeader, read_model_header
from .panel_job import JobContext
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, format_size
from .viewer_palette import ViewerPalette


def short_count(value: float) -> str:
    """``7_241_732_096`` -> ``7.24 B``."""
    for limit, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if value >= limit:
            return f"{value / limit:.3g} {unit}"
    return f"{value:g}"


class ModelHeaderPanel(StructuredPanel):
    """Summary on top, tensor and metadata tables below."""

    SUPPORTED_EXTENSIONS = frozenset({".safetensors", ".gguf"})
    CAPABILITIES = ViewerCapabilities.SEARCH

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        self.cards = CardArea(2, self.splitter)
        self.tabs = QTabWidget(self.splitter)
        self.tabs.setDocumentMode(True)
        self.tensors = RecordTable([
            Column(lambda: tr("Name"), stretch=True),
            Column(lambda: tr("Shape"), text=shape_text),
            Column(lambda: tr("Type")),
            Column(lambda: tr("Parameters"), text=lambda value: f"{value:,}", numeric=True),
            Column(lambda: tr("Size"), text=lambda value: format_size(value or 0), numeric=True),
            Column(lambda: tr("Offset"), text=lambda value: f"{value:,}", numeric=True),
        ], self.tabs)
        self.metadata = RecordTable([
            Column(lambda: tr("Key")),
            Column(lambda: tr("Value"), stretch=True),
        ], self.tabs)
        self.tabs.addTab(self.tensors, "")
        self.tabs.addTab(self.metadata, "")
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([220, 400])
        layout.addWidget(self.splitter)

    def read_file(self, ctx: JobContext, filepath: str) -> ModelHeader:
        return read_model_header(filepath, ctx)

    def show_result(self, result: ModelHeader) -> None:
        meta = result.metadata
        architecture = meta.get("general.architecture", "")
        facts = [
            Fact(tr("Format"), result.format),
            Fact(tr("Architecture"), architecture or meta.get("modelspec.architecture", "")),
            Fact(tr("Parameters"), f"{short_count(result.parameters)} ({result.parameters:,})"),
            Fact(tr("Tensors"), f"{len(result.tensors):,}"),
            Fact(tr("Context length"), meta.get(f"{architecture}.context_length", "")),
            Fact(tr("Layers"), meta.get(f"{architecture}.block_count", "")),
            Fact(tr("License"), meta.get("general.license", "") or meta.get("license", "")),
        ]
        self.cards.set_card(0, meta.get("general.name", "") or os.path.basename(self.filepath), facts)
        self.cards.set_card(1, tr("Types"), [
            Fact(name, f"{short_count(parameters)}, {format_size(size)}, {tr('Tensors')}: {count:,}")
            for name, count, parameters, size in result.by_dtype()
        ])
        self.tensors.set_rows([(t.name, t.shape, t.dtype, t.elements, t.nbytes, t.offset) for t in result.tensors])
        self.metadata.set_rows(list(meta.items()))
        self.tabs.setTabVisible(1, bool(meta))
        self.show_banner("\n".join(result.notes))

    def clear_content(self) -> None:
        self.cards.clear_cards()
        self.tensors.set_rows([])
        self.metadata.set_rows([])

    @property
    def filter_edit(self) -> QLineEdit:
        return (self.tabs.currentWidget() or self.tensors).filter_edit  # type: ignore[attr-defined]

    def show_search_bar(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.cards.apply_palette(pal)
        self.tensors.apply_theme()
        self.metadata.apply_theme()

    def focus_content(self) -> None:
        self.tensors.view.setFocus()

    def retranslate_ui(self) -> None:
        self.tabs.setTabText(0, tr("Tensors"))
        self.tabs.setTabText(1, tr("Metadata"))
        self.tensors.retranslate_ui()
        self.metadata.retranslate_ui()
        super().retranslate_ui()
