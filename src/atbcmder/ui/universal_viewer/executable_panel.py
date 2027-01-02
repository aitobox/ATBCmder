"""ExecutablePanel — headers, sections, libraries and symbols of program files."""
from __future__ import annotations

import os
from dataclasses import replace
from typing import Any, Callable, Optional

from PySide6.QtWidgets import QComboBox, QTabWidget, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr

from .base_panel import ViewerCapabilities
from .executable_info import ExecutableInfo
from .executable_reader import read_executable
from .fact_card import Badge, CardArea, Fact
from .panel_job import JobContext
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, format_size
from .viewer_palette import ViewerPalette


def _hex(value: Any) -> str:
    return f"0x{value:x}" if isinstance(value, int) else str(value or "")


def _kind_text(kind: str) -> str:
    texts: dict[str, Callable[[], str]] = {
        "executable": lambda: tr("Program"), "library": lambda: tr("Library"), "object": lambda: tr("Object File"),
        "module": lambda: tr("Module"),
    }
    return texts[kind]() if kind in texts else ""


def _headers_only(info: ExecutableInfo) -> ExecutableInfo:
    """A copy to show while the worker goes on filling *info*."""
    return replace(info, protections=list(info.protections), libraries=list(info.libraries),
                   signature=[], imports=[], exports=[])


class ExecutablePanel(StructuredPanel):
    """Reads the file as data; it is neither loaded nor run."""

    SUPPORTED_EXTENSIONS = frozenset({".exe", ".dll", ".so", ".dylib", ".wasm", ".o", ".pyd"})
    CAPABILITIES = ViewerCapabilities.SEARCH

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.combo_architecture = QComboBox(content)
        self.combo_architecture.currentIndexChanged.connect(self._show_program)
        layout.addWidget(self.combo_architecture)
        self.tabs = QTabWidget(content)
        self.tabs.setDocumentMode(True)
        self.cards = CardArea(2, self.tabs)
        self.sections = RecordTable([
            Column(lambda: tr("Name"), mono=True, stretch=True),
            Column(lambda: tr("Address"), text=_hex, numeric=True, mono=True),
            Column(lambda: tr("Offset"), text=_hex, numeric=True, mono=True),
            Column(lambda: tr("Size"), text=lambda value: format_size(value or 0), numeric=True),
            Column(lambda: tr("Permissions"), mono=True),
        ], self.tabs)
        self.libraries = RecordTable([Column(lambda: tr("Library"), mono=True, stretch=True)], self.tabs)
        self.imports = RecordTable([
            Column(lambda: tr("Name"), mono=True, stretch=True), Column(lambda: tr("Library"))], self.tabs)
        self.exports = RecordTable([
            Column(lambda: tr("Name"), mono=True, stretch=True),
            Column(lambda: tr("Address"), text=_hex, numeric=True, mono=True)], self.tabs)
        self._tables = (self.sections, self.libraries, self.imports, self.exports)
        for page in (self.cards, *self._tables):
            self.tabs.addTab(page, "")
        layout.addWidget(self.tabs, 1)

    # -- loading -----------------------------------------------------------

    def read_file(self, ctx: JobContext, filepath: str) -> list[ExecutableInfo]:
        return read_executable(
            filepath, check=ctx.check,
            on_headers=lambda found: ctx.publish([_headers_only(info) for info in found]))

    def show_result(self, result: list[ExecutableInfo]) -> None:
        names = [info.architecture or info.format for info in result]
        combo = self.combo_architecture
        if [combo.itemText(number) for number in range(combo.count())] != names:
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(names)
            combo.blockSignals(False)
        combo.setVisible(len(result) > 1)
        self._show_program()

    def _program(self) -> Optional[ExecutableInfo]:
        number = max(0, self.combo_architecture.currentIndex())
        return self._result[number] if self._result and number < len(self._result) else None

    def _show_program(self, _index: int = 0) -> None:
        info = self._program()
        if info is None:
            return
        badges = [Badge(f"{'✓' if active else '✗'} {name}", "ok" if active else "info")
                  for name, active in info.protections]
        self.cards.set_card(0, os.path.basename(self.filepath), [
            Fact(tr("Format"), info.format),
            Fact(tr("Architecture"), info.architecture),
            Fact(tr("Type"), _kind_text(info.kind)),
            Fact(tr("Byte Order"), info.byte_order),
            Fact(tr("Entry Point"), _hex(info.entry), mono=True),
            *(Fact(name, value, copyable=len(value) > 24) for name, value in info.facts),
        ], badges)
        self.cards.set_card(1, tr("Signature (not verified)"), [Fact(name, value) for name, value in info.signature])
        for table, rows in zip(self._tables, (
                info.sections, [(name,) for name in info.libraries], info.imports, info.exports), strict=True):
            table.set_rows(rows)
        self._name_tabs()
        self.show_banner(tr("The file is damaged or incomplete.") + f" ({info.problem})" if info.problem else "")

    def clear_content(self) -> None:
        self.cards.clear_cards()
        for table in self._tables:
            table.set_rows([])
        self.combo_architecture.hide()
        self._name_tabs()

    # -- appearance --------------------------------------------------------

    def _name_tabs(self) -> None:
        """Tab titles with the number of entries, so that empty tabs need no visit."""
        self.tabs.setTabText(0, tr("Overview"))
        titles = (tr("Sections"), tr("Libraries"), tr("Imports"), tr("Exports"))
        for number, (title, table) in enumerate(zip(titles, self._tables, strict=True), 1):
            self.tabs.setTabText(number, f"{title} ({table.model.total_rows:,})")

    def show_search_bar(self) -> None:
        """Go to the filter of the visible table; from the overview, to the first table with symbols."""
        if self.tabs.currentWidget() is self.cards:
            tables = (self.imports, self.exports, self.sections)
            self.tabs.setCurrentWidget(next((table for table in tables if table.model.total_rows), self.sections))
        table = self.tabs.currentWidget()
        if isinstance(table, RecordTable):
            table.filter_edit.setFocus()
            table.filter_edit.selectAll()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.cards.apply_palette(pal)
        for table in self._tables:
            table.apply_theme()

    def focus_content(self) -> None:
        page = self.tabs.currentWidget()
        (page.view if isinstance(page, RecordTable) else self.cards).setFocus()

    def retranslate_ui(self) -> None:
        for table in self._tables:
            table.retranslate_ui()
        self._name_tabs()
        super().retranslate_ui()
