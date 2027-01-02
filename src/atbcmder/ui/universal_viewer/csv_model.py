"""Table model of a large CSV file: only the rows on screen are read."""
from __future__ import annotations

from array import array
from typing import Any, Callable, Iterator, Optional, Sequence

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget

from .csv_rows import CsvRows
from .data_records import BLOCK_LINES
from .panel_job import JobContext, PanelJobSlot, note_model_call
from .sheet_filters import Arrangement
from .sheet_model import VirtualSpreadsheetModel, cell_data

Index = QModelIndex | QPersistentModelIndex
_ROOT = QModelIndex()
#: Sorting keeps a key for every row in memory, so larger files cannot be sorted.
MAX_SORTED_ROWS = 3_000_000
SAMPLE_ROWS = 200


class CsvTableModel(VirtualSpreadsheetModel):
    """Shows the rows of a :class:`CsvRows`, which grows while the file is being indexed."""

    #: Filtering or sorting started or ended.
    busy_changed = Signal(bool)

    def __init__(self, rows: CsvRows, parent: Optional[QWidget] = None) -> None:
        super().__init__(iter(()), parent=parent)
        self.rows = rows
        self._arrangement = Arrangement()
        self._missing: set[int] = set()
        self._reader = PanelJobSlot(self)
        self._arranger = PanelJobSlot(self)
        self._read_timer = QTimer(self)
        self._read_timer.setSingleShot(True)
        self._read_timer.timeout.connect(self._read_missing)
        self._shown = len(rows)
        sample = [rows.cached(number)[1] for number in range(min(SAMPLE_ROWS, len(rows)))]
        self._col_count = max((len(row) for row in sample if row), default=0)

    @property
    def is_busy(self) -> bool:
        return self._arranger.is_running

    @property
    def is_reading(self) -> bool:
        return self._reader.is_running or self._read_timer.isActive()

    @property
    def can_sort(self) -> bool:
        return len(self.rows) <= MAX_SORTED_ROWS

    def rows_added(self) -> None:
        """Show rows that the index found meanwhile."""
        count = len(self.rows)
        if self._numbers is None and count > self._shown:
            self.beginInsertRows(_ROOT, self._shown, count - 1)
            self._shown = count
            self.endInsertRows()

    def close(self) -> None:
        super().close()
        self._read_timer.stop()
        self._reader.cancel()
        self._arranger.cancel()

    # -- filters and order -------------------------------------------------

    def arrange(self, arrangement: Arrangement) -> None:
        """Filter and sort all rows on a worker; the old rows stay until that is done."""
        self._arrangement = arrangement
        self._arranger.cancel()
        if arrangement.is_plain:
            self._show_rows(None)
            return
        rows = self.rows
        self.busy_changed.emit(True)
        self._arranger.start(
            lambda context: arrangement.apply(rows.walk(None, context.check)),
            on_done=self._show_rows, on_error=self._on_arrange_failed)

    def _show_rows(self, numbers: Optional[array]) -> None:
        self.beginResetModel()
        self._numbers = numbers
        self._shown = len(self.rows) if numbers is None else len(numbers)
        self.endResetModel()
        self.busy_changed.emit(False)
        self.arranged.emit()

    def _on_arrange_failed(self, error: Exception) -> None:
        self.busy_changed.emit(False)
        self.load_error.emit(str(error))

    # -- cells -------------------------------------------------------------

    def rowCount(self, parent: Index = _ROOT) -> int:
        note_model_call()
        # The base class asks before this model has its rows.
        return 0 if parent.isValid() else getattr(self, "_shown", 0)

    def canFetchMore(self, parent: Index = _ROOT) -> bool:
        return False

    def cell_text(self, row: int, col: int) -> Optional[str]:
        if not 0 <= row < self._shown:
            return ""
        number = self.row_number(row)
        known, cells = self.rows.cached(number)
        if not known:
            self._missing.add(number)
            if not self.is_reading:
                self._read_timer.start(0)
            return None
        return cells[col] if 0 <= col < len(cells) else ""

    def header_cells(self) -> list[str]:
        known, cells = self.rows.cached(0) if len(self.rows) else (False, None)
        return cells if known and cells else []

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        note_model_call()
        return super().headerData(section, orientation, role)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        note_model_call()
        if not index.isValid():
            return None
        text = self.cell_text(index.row(), index.column())
        if text is None:
            return "…" if role == Qt.ItemDataRole.DisplayRole else None
        return cell_data(text, role)

    def longest_texts(self, column: int, *, rows: int = SAMPLE_ROWS, count: int = 4) -> list[str]:
        cached = (self.rows.cached(number)[1] for number in range(min(rows, len(self.rows))))
        texts = [cells[column][:200].split("\n", 1)[0] for cells in cached if cells and column < len(cells)]
        return sorted(texts, key=len, reverse=True)[:count]

    def walk_shown(self, positions: Sequence[range], check: Callable[[], None]) -> Iterator[tuple[int, list[str]]]:
        numbers, shown = self._numbers, self._shown
        for span in positions:
            span = range(span.start, min(span.stop, shown))
            if numbers is not None:
                wanted: Sequence[int] = numbers[span.start:span.stop]
            elif len(span) == len(self.rows):
                yield from self.rows.walk(None, check)
                continue
            else:
                wanted = span
            found = self.rows.walk(wanted, check)
            yield from ((row, cells) for row, (_number, cells) in zip(span, found, strict=False))

    # -- rows that are still in the file -----------------------------------

    def _read_missing(self) -> None:
        # The rows asked for last are the ones on screen now.
        numbers, rows = sorted(self._missing), self.rows
        self._missing.clear()
        if not numbers:
            return

        def work(context: JobContext) -> dict[int, list[list[str]]]:
            return rows.load(numbers, context.check)

        self._reader.start(work, on_done=self._on_read, on_error=lambda error: self.load_error.emit(str(error)))

    def _on_read(self, blocks: dict[int, list[list[str]]]) -> None:
        self.rows.store(blocks)
        self._missing.clear()  # rows still on screen ask again while they are painted
        widest = max((len(cells) for block in blocks.values() for cells in block), default=0)
        if widest > self._col_count:
            self.beginInsertColumns(_ROOT, self._col_count, widest - 1)
            self._col_count = widest
            self.endInsertColumns()
        if self._shown and self._col_count:
            first = self._first_position(min(blocks, default=0) * BLOCK_LINES)
            self.dataChanged.emit(self.index(first, 0), self.index(self._shown - 1, self._col_count - 1))

    def _first_position(self, number: int) -> int:
        """A shown row at or before the row with *number*."""
        return min(number, self._shown - 1) if self._numbers is None else 0
