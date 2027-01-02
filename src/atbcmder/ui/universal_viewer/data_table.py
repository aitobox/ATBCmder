"""DataTable — a sortable table of records, which may still be in a file."""
from __future__ import annotations

import json
from array import array
from typing import Any, Callable, Optional, Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QItemSelectionModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence
from PySide6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QMenu, QTableView, QWidget

from atbcmder.core.i18n import tr

from .data_records import ListRecords, Records, cell_text, cell_value, sorted_rows
from .panel_job import JobContext, PanelJobSlot, note_model_call
from .viewer_palette import viewer_palette

Index = QModelIndex | QPersistentModelIndex
_ROOT = QModelIndex()
MAX_TOOLTIP_CHARS = 2000
MAX_COLUMN_WIDTH = 360
#: Smaller tables are sorted at once, without a worker.
SYNC_SORT_ROWS = 5000


class RecordsModel(QAbstractTableModel):
    """Shows the records in *rows* order and asks for the ones that are not in memory."""

    #: :attr:`missing` got the number of a record that is not in memory.
    needed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.records: Records = ListRecords([])
        self.columns: list[str] = []
        #: Numbers of the shown records; ``None`` for all in file order.
        self.rows: Optional[Sequence[int]] = None
        self.missing: set[int] = set()
        self._count = 0

    def reset(self, records: Records, columns: list[str]) -> None:
        self.beginResetModel()
        self.records, self.columns, self.rows = records, columns, None
        self._count = len(records)
        self.missing.clear()
        self.endResetModel()

    def set_rows(self, rows: Optional[Sequence[int]]) -> None:
        self.beginResetModel()
        self.rows = rows
        self._count = len(self.records) if rows is None else len(rows)
        self.endResetModel()

    def records_added(self) -> None:
        """Show records that were added to the end."""
        count = len(self.records)
        if self.rows is None and count > self._count:
            self.beginInsertRows(_ROOT, self._count, count - 1)
            self._count = count
            self.endInsertRows()

    def record_number(self, row: int) -> int:
        return row if self.rows is None else self.rows[row]

    def record(self, row: int) -> tuple[bool, Any]:
        """Whether the record of *row* is in memory, and the record."""
        number = self.record_number(row)
        known, value = self.records.cached(number)
        if not known:
            self.missing.add(number)
            self.needed.emit()
        return known, value

    def rowCount(self, parent: Index = _ROOT) -> int:
        note_model_call()
        return 0 if parent.isValid() else self._count

    def columnCount(self, parent: Index = _ROOT) -> int:
        return 0 if parent.isValid() else max(1, len(self.columns))

    def column_name(self, column: int) -> str:
        return self.columns[column] if column < len(self.columns) else ""

    def value(self, row: int, column: int) -> tuple[bool, Any]:
        known, record = self.record(row)
        return known, cell_value(record, self.column_name(column), first=column == 0) if known else None

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        note_model_call()
        if not index.isValid() or role not in (
            Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.TextAlignmentRole, Qt.ItemDataRole.ForegroundRole,
        ):
            return None
        known, value = self.value(index.row(), index.column())
        if role == Qt.ItemDataRole.DisplayRole:
            return cell_text(value).replace("\n", " ") if known else "…"
        if role == Qt.ItemDataRole.ToolTipRole:
            text = cell_text(value, MAX_TOOLTIP_CHARS)
            return text if len(text) > 30 or "\n" in text else None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            number = isinstance(value, (int, float)) and not isinstance(value, bool)
            side = Qt.AlignmentFlag.AlignRight if number else Qt.AlignmentFlag.AlignLeft
            return side | Qt.AlignmentFlag.AlignVCenter
        if isinstance(value, (dict, list, bool)):
            return QColor(viewer_palette().secondary_fg)
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        note_model_call()
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Vertical:
            return str(self.record_number(section)) if section < self._count else None
        return self.column_name(section) or tr("Value")


def ignore_selection(header: QHeaderView, model: QAbstractTableModel) -> None:
    """Keep *header* from asking for every row of a selected column each time it is painted.

    Clicks on it still select columns; only its own look no longer depends on the selection.
    """
    header.setSelectionModel(QItemSelectionModel(model, model))


class DataTable(QTableView):
    """Table of a list of objects. A click on a header sorts up, down, and not at all."""

    #: The record of a row was opened with a double click or Return.
    record_opened = Signal(int)
    #: The table is, or stops being, busy sorting.
    busy_changed = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._model = RecordsModel(self)
        self.setModel(self._model)
        self._filtered: Optional[Sequence[int]] = None
        self._sort: Optional[tuple[int, bool]] = None
        self._reader = PanelJobSlot(self)
        self._sorter = PanelJobSlot(self)
        self._read_timer = QTimer(self)
        self._read_timer.setSingleShot(True)
        self._read_timer.timeout.connect(self._read_missing)
        self._model.needed.connect(self._request)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        ignore_selection(self.horizontalHeader(), self._model)
        self.horizontalHeader().setSortIndicatorShown(True)
        self.horizontalHeader().setSortIndicatorClearable(True)
        self.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.horizontalHeader().sortIndicatorChanged.connect(self._on_sort_changed)
        self.horizontalHeader().setSectionsClickable(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)
        self.doubleClicked.connect(lambda index: self.record_opened.emit(self._model.record_number(index.row())))

    # -- content -----------------------------------------------------------

    @property
    def records(self) -> Records:
        return self._model.records

    @property
    def shown_rows(self) -> int:
        return self._model.rowCount()

    @property
    def columns(self) -> list[str]:
        return self._model.columns

    @property
    def is_busy(self) -> bool:
        return self._reader.is_running or self._sorter.is_running or self._read_timer.isActive()

    def set_records(self, records: Records, columns: list[str]) -> None:
        self._reader.cancel()
        self._sorter.cancel()
        self._read_timer.stop()
        self._filtered = self._sort = None
        header = self.horizontalHeader()
        header.blockSignals(True)
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        header.blockSignals(False)
        self._model.reset(records, columns)
        self.scrollToTop()
        self._fit_columns()

    def records_added(self) -> None:
        before = len(str(self._model.rowCount()))
        self._model.records_added()
        if len(str(self._model.rowCount())) != before:
            self._fit_columns()

    def set_filter(self, rows: Optional[Sequence[int]]) -> None:
        """Show only these records; ``None`` shows all. The sort order stays."""
        self._filtered = rows
        self._arrange()

    def cell(self, row: int, column: int) -> str:
        return self._model.data(self._model.index(row, column)) or ""

    def _fit_columns(self) -> None:
        metrics, count = self.fontMetrics(), self._model.rowCount()
        digits = max(4, len(str(len(self._model.records))) + 1)
        self.verticalHeader().setFixedWidth(metrics.horizontalAdvance("0" * digits) + 12)
        sample = dict.fromkeys([*range(min(50, count)), *range(max(0, count - 50), count)])
        for column in range(self._model.columnCount()):
            texts = [self._model.column_name(column) + "    "]
            for row in sample:
                known, value = self._model.records.cached(row)
                if known:
                    texts.append(cell_text(cell_value(value, self._model.column_name(column), first=column == 0), 80))
            width = max(metrics.horizontalAdvance(text) for text in texts) + 16
            self.setColumnWidth(column, min(MAX_COLUMN_WIDTH, max(90, width)))

    # -- records that are still in the file --------------------------------

    def _request(self) -> None:
        if not self._reader.is_running and not self._read_timer.isActive():
            self._read_timer.start(0)

    def _read_missing(self) -> None:
        rows, records = sorted(self._model.missing), self._model.records
        self._model.missing.clear()
        if not rows:
            return

        def work(ctx: JobContext) -> dict[int, list[Any]]:
            return records.load(rows, ctx.check)

        self._reader.start(work, on_done=self._on_read, on_error=lambda _error: self._model.missing.clear())

    def _on_read(self, blocks: dict[int, list[Any]]) -> None:
        self._model.records.store(blocks)
        self._model.missing.clear()  # rows still on screen ask again while they are painted
        self.viewport().update()

    # -- order -------------------------------------------------------------

    def _on_sort_changed(self, column: int, order: Qt.SortOrder) -> None:
        self._sort = None if column < 0 else (column, order == Qt.SortOrder.DescendingOrder)
        self._arrange()

    def _arrange(self) -> None:
        self._sorter.cancel()
        rows, records = self._filtered, self._model.records
        if self._sort is None:
            self._set_rows(rows)
            return
        column, descending = self._sort
        name = self._model.column_name(column)

        def work(check: Callable[[], None]) -> array:
            return sorted_rows(records, rows, name, first=column == 0, descending=descending, check=check)

        if isinstance(records, ListRecords) and len(records) <= SYNC_SORT_ROWS:
            self._set_rows(work(lambda: None))
            return
        self.busy_changed.emit(True)
        self._sorter.start(lambda ctx: work(ctx.check), on_done=self._set_rows,
                           on_error=lambda _error: self._set_rows(rows))

    def _set_rows(self, rows: Optional[Sequence[int]]) -> None:
        self._model.set_rows(rows)
        self.scrollToTop()
        self.busy_changed.emit(False)

    # -- clipboard ---------------------------------------------------------

    def _show_menu(self, position: QPoint) -> None:
        index = self.indexAt(position)
        if not index.isValid():
            return
        menu = QMenu(self)
        for title, slot in (
            (tr("Copy Value"), lambda: self.copy_cell(index.row(), index.column())),
            (tr("Copy Row"), self.copy_rows),
        ):
            action = QAction(title, menu)
            action.triggered.connect(lambda _checked=False, run=slot: run())
            menu.addAction(action)
        menu.exec(self.viewport().mapToGlobal(position))

    def copy_cell(self, row: int, column: int) -> None:
        known, value = self._model.value(row, column)
        if known:
            QApplication.clipboard().setText(cell_text(value, 0))

    def copy_rows(self) -> None:
        """Copy the selected records, one JSON document per line."""
        rows = sorted({index.row() for index in self.selectedIndexes()})
        known = [record for found, record in (self._model.record(row) for row in rows) if found]
        QApplication.clipboard().setText(
            "\n".join(json.dumps(record, ensure_ascii=False, default=str) for record in known))

    def keyPressEvent(self, event: Any) -> None:
        index = self.currentIndex()
        if event.matches(QKeySequence.StandardKey.Copy) and index.isValid():
            if len(self.selectedIndexes()) > 1:
                self.copy_rows()
            else:
                self.copy_cell(index.row(), index.column())
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() and index.isValid():
            self.record_opened.emit(self._model.record_number(index.row()))
        else:
            super().keyPressEvent(event)

    # -- appearance --------------------------------------------------------

    def set_table_font(self, font: QFont) -> None:
        self.setFont(font)
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 8)
        self._fit_columns()
