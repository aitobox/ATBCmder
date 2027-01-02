"""DatasetPanel — tables of Parquet, Arrow, Feather, DuckDB and HDF5 files, page by page."""
from __future__ import annotations

import os
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget

from atbcmder.core.i18n import safe_tr, tr

from .base_panel import ViewerCapabilities
from .dataset_source import MAX_COLUMNS, DatasetError, DatasetSource, DatasetTable, Row, open_dataset
from .fact_card import CardArea, Fact
from .panel_job import JobContext, PanelJobSlot
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, ViewerFileError, format_size
from .viewer_palette import ViewerPalette

_LABELS: dict[str, Callable[[], str]] = {
    "Row Groups": lambda: tr("Row Groups"), "Version": lambda: tr("Version"), "Created by": lambda: tr("Created by"),
    "Groups": lambda: tr("Groups"), "Shape": lambda: tr("Shape"), "Type": lambda: tr("Type"),
    "Chunks": lambda: tr("Chunks"),
}


def _count(value: Any) -> str:
    return f"{value:,}" if isinstance(value, int) else ""


def _size(value: Any) -> str:
    return format_size(value) if isinstance(value, int) else ""


def _facts(pairs: list[tuple[str, str]]) -> list[Fact]:
    return [Fact(_LABELS[name]() if name in _LABELS else name.removeprefix("@"), value) for name, value in pairs]


class DatasetPanel(StructuredPanel):
    """Lists the tables of a file; of the chosen one, a page of rows is read at a time."""

    SUPPORTED_EXTENSIONS = frozenset({".parquet", ".arrow", ".feather", ".duckdb", ".h5", ".hdf5"})
    CAPABILITIES = ViewerCapabilities.SEARCH

    def build_ui(self, content: QWidget) -> None:
        self._rows_job = PanelJobSlot(self)
        self._current = -1
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, content)
        layout.addWidget(self.splitter)
        self.tables = RecordTable([
            Column(lambda: tr("Name"), stretch=True),
            Column(lambda: tr("Rows"), text=_count, numeric=True),
            Column(lambda: tr("Columns"), text=_count, numeric=True),
        ], self.splitter)
        self.tables.current_changed.connect(self._select_table)
        self.tabs = QTabWidget(self.splitter)
        self.tabs.setDocumentMode(True)
        self.rows = RecordTable([Column(lambda: "")], self.tabs)
        self.page_label, self.page_box = QLabel(self.rows.filter_bar), QSpinBox(self.rows.filter_bar)
        self.page_box.setMinimum(1)
        self.page_box.setKeyboardTracking(False)
        self.page_box.valueChanged.connect(self._read_page)
        for widget in (self.page_label, self.page_box):
            self.rows.filter_row.addWidget(widget)
        self.columns = RecordTable([
            Column(lambda: tr("Name"), stretch=True),
            Column(lambda: tr("Type"), mono=True),
            Column(lambda: tr("Empty"), text=_count, numeric=True),
            Column(lambda: tr("Minimum")),
            Column(lambda: tr("Maximum")),
            Column(lambda: tr("Compression")),
            Column(lambda: tr("Packed"), text=_size, numeric=True),
            Column(lambda: tr("Size"), text=_size, numeric=True),
        ], self.tabs)
        self.cards = CardArea(2, self.tabs)
        for page in (self.rows, self.columns, self.cards):
            self.tabs.addTab(page, "")
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([260, 640])

    # -- loading -----------------------------------------------------------

    @property
    def is_loading(self) -> bool:
        return self._job.is_running or self._rows_job.is_running

    def read_file(self, ctx: JobContext, filepath: str) -> DatasetSource:
        try:
            source = open_dataset(filepath, ctx.check)
        except DatasetError as exc:
            raise ViewerFileError(safe_tr("Could not preview file: %s", str(exc))) from exc
        if not source.tables:
            raise ViewerFileError(tr("This file contains no tables."))
        return source

    def show_result(self, result: DatasetSource) -> None:
        self.tables.setVisible(len(result.tables) > 1)
        if self._current < 0:
            self.tables.set_rows([(table.name, table.rows, len(table.columns)) for table in result.tables])
            first = next((n for n, table in enumerate(result.tables) if table.rows != 0 and not table.problem), 0)
            self.tables.select_source_row(first)
            self._select_table(first)
        else:
            self._show_facts()

    def _table(self) -> Optional[DatasetTable]:
        source: Optional[DatasetSource] = self._result
        return source.tables[self._current] if source is not None and self._current >= 0 else None

    def _select_table(self, number: int) -> None:
        if self._result is None or number < 0 or number == self._current:
            return
        self._current = number
        table = self._table()
        assert table is not None
        # The first column counts the rows, so that a sorted page can be put back in order.
        self.rows.set_rows([], [
            Column(lambda: "#", text=_count, numeric=True),
            *(Column(lambda name=column.name: name) for column in table.columns[:MAX_COLUMNS])])
        self.columns.set_rows([
            (c.name, c.type, c.nulls, c.minimum, c.maximum, c.compression, c.packed, c.size) for c in table.columns])
        self.page_box.blockSignals(True)
        self.page_box.setValue(1)
        self.page_box.blockSignals(False)
        self._limit_pages(table)
        self._show_facts()
        self._read_page()

    def _limit_pages(self, table: DatasetTable) -> None:
        pages = None if table.rows is None else max(1, -(-table.rows // table.page_rows))
        self.page_box.setMaximum(pages or 1_000_000)
        self.page_box.setSuffix(f" / {pages:,}" if pages else "")
        for widget in (self.page_label, self.page_box):
            widget.setVisible(pages != 1)

    def _read_page(self, _page: int = 0) -> None:
        source, table, number = self._result, self._table(), self._current
        if table is None:
            return
        self._rows_job.cancel()
        self._show_notes(table.problem)
        if table.problem or table.rows == 0:
            return
        start = (self.page_box.value() - 1) * table.page_rows
        self._rows_job.start(
            lambda ctx: source.read_rows(number, start, ctx.check),
            on_done=lambda rows: self._show_rows(start, rows),
            on_error=lambda error: self._show_notes(safe_tr("Could not preview file: %s", str(error)), error=True))

    def _show_rows(self, start: int, rows: list[Row]) -> None:
        self.rows.set_rows([(start + number, *row) for number, row in enumerate(rows, 1)])
        table = self._table()
        if table is not None and table.rows is None and len(rows) < table.page_rows and (rows or not start):
            table.rows = start + len(rows)  # a view ends here
            self._limit_pages(table)

    def _show_notes(self, problem: str, *, error: bool = False) -> None:
        table = self._table()
        if not problem and table is not None and len(table.columns) > MAX_COLUMNS:
            problem = safe_tr("Only the first %d columns are shown.", MAX_COLUMNS)
        self.show_banner(problem, error=error)

    def _show_facts(self) -> None:
        source, table = self._result, self._table()
        if source is None or table is None:
            return
        packed = sum(column.packed or 0 for column in table.columns)
        size = sum(column.size or 0 for column in table.columns)
        facts = [Fact(tr("Rows"), _count(table.rows)), Fact(tr("Columns"), _count(len(table.columns)))]
        if packed and size:
            facts.append(Fact(tr("Compression"), f"{format_size(size)} → {format_size(packed)} ({packed / size:.0%})"))
        own = [*facts, *_facts(table.facts)]
        about_file = _facts(source.facts)
        title = os.path.basename(self.filepath)
        if table.name:
            self.cards.set_card(0, table.name, own)
            self.cards.set_card(1, title, about_file)
        else:
            self.cards.set_card(0, title, [*own, *about_file])

    def clear_content(self) -> None:
        self._rows_job.cancel()
        self._current = -1
        for table in (self.tables, self.rows, self.columns):
            table.set_rows([])
        self.cards.clear_cards()

    # -- appearance --------------------------------------------------------

    def show_search_bar(self) -> None:
        if self.tabs.currentWidget() is self.cards:
            self.tabs.setCurrentWidget(self.rows)
        table = self.tabs.currentWidget()
        if isinstance(table, RecordTable):
            table.filter_edit.setFocus()
            table.filter_edit.selectAll()

    def focus_content(self) -> None:
        page = self.tabs.currentWidget()
        (page.view if isinstance(page, RecordTable) else self.cards).setFocus()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.cards.apply_palette(pal)
        for table in (self.tables, self.rows, self.columns):
            table.apply_theme()

    def retranslate_ui(self) -> None:
        for table in (self.tables, self.rows, self.columns):
            table.retranslate_ui()
        for number, title in enumerate((tr("Data"), tr("Columns"), tr("Overview"))):
            self.tabs.setTabText(number, title)
        self.page_label.setText(tr("Page"))
        self.page_box.setAccessibleName(tr("Page"))
        super().retranslate_ui()
