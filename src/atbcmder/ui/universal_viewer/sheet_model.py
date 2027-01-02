"""Table models of the spreadsheet viewer: rows that arrive from an iterator."""
from __future__ import annotations

import heapq
import logging
import re
from typing import Any, Callable, Iterator, Optional, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import QWidget

from .sheet_filters import Arrangement

_log = logging.getLogger(__name__)
_NUMERIC_RE = re.compile(r"^-?\$?\d+([.,]\d+)?%?$")
_INVALID_INDEX = QModelIndex()
#: Rows of a sheet in memory that are filtered, sorted, and searched.
MAX_ARRANGED_ROWS = 200_000


def column_letters(col_idx: int) -> str:
    """Convert a 0-indexed column index to Excel column name (0 -> 'A', 27 -> 'AB')."""
    result = []
    col_idx += 1
    while col_idx > 0:
        col_idx, remainder = divmod(col_idx - 1, 26)
        result.append(chr(65 + remainder))
    return "".join(reversed(result))


def cell_data(text: str, role: int) -> Any:
    """What a view gets for a cell that holds *text*."""
    if role == Qt.ItemDataRole.DisplayRole:
        return text
    if role == Qt.ItemDataRole.ToolTipRole:
        return text if len(text) > 25 or "\n" in text else None
    if role == Qt.ItemDataRole.TextAlignmentRole:
        number = _NUMERIC_RE.match(text.strip())
        side = Qt.AlignmentFlag.AlignRight if number else Qt.AlignmentFlag.AlignLeft
        return side | Qt.AlignmentFlag.AlignVCenter
    return None


class VirtualSpreadsheetModel(QAbstractTableModel):
    """Virtual table model with lazy incremental row loading via canFetchMore / fetchMore."""

    load_error = Signal(str)
    #: The rows were filtered or sorted.
    arranged = Signal()

    def __init__(
        self,
        row_generator: Iterator[Sequence[Any]],
        batch_size: int = 500,
        headers: Optional[Sequence[str]] = None,
        parent: Optional[QWidget] = None,
        *,
        formulas: Optional[dict[tuple[int, int], str]] = None,
        show_formulas: bool = False,
    ) -> None:
        super().__init__(parent)
        self._iterator: Iterator[Sequence[Any]] = iter(row_generator)
        self._batch_size: int = max(50, batch_size)
        self._headers: Optional[list[str]] = list(headers) if headers is not None else None
        self._all_rows: list[list[str]] = []
        #: The rows on show; the same list as ``_all_rows`` while the sheet is in file order.
        self._loaded_rows: list[list[str]] = self._all_rows
        #: Numbers of the shown rows; ``None`` while the sheet is in file order.
        self._numbers: Optional[Sequence[int]] = None
        self._formulas: dict[tuple[int, int], str] = dict(formulas) if formulas else {}
        self._show_formulas: bool = bool(show_formulas)
        self._col_count: int = len(self._headers) if self._headers else 0
        self._has_more: bool = True
        self._peek: Optional[list[str]] = None
        self._fetching: bool = False
        self.last_error: Optional[str] = None

        # The initial batch is built before any view observes the model.
        self._loaded_rows = self._all_rows = self._read_next_batch()
        self._col_count = max(self._col_count, max(map(len, self._loaded_rows), default=0))

    def set_formulas(self, formulas: dict[tuple[int, int], str]) -> None:
        self._formulas = dict(formulas)
        if self._show_formulas and self._loaded_rows and self._col_count > 0:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._loaded_rows) - 1, self._col_count - 1),
                [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole],
            )

    def get_formula(self, row: int, col: int) -> Optional[str]:
        if not self._formulas or not 0 <= row < self.rowCount():
            return None
        return self._formulas.get((self.row_number(row), col))

    def set_show_formulas(self, show: bool) -> None:
        show = bool(show)
        if self._show_formulas == show:
            return
        self._show_formulas = show
        if self._loaded_rows and self._col_count > 0:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._loaded_rows) - 1, self._col_count - 1),
                [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole],
            )

    def fetch_all(self, max_rows: int = MAX_ARRANGED_ROWS) -> None:
        while self.canFetchMore() and self.rowCount() < max_rows:
            self.fetchMore()

    # -- filters and order -------------------------------------------------

    def arrange(self, arrangement: Arrangement) -> None:
        """Filter and sort the rows, reading up to MAX_ARRANGED_ROWS of them first."""
        if not arrangement.is_plain:
            self.fetch_all(MAX_ARRANGED_ROWS)
        self.beginResetModel()
        if arrangement.is_plain:
            self._numbers, self._loaded_rows = None, self._all_rows
        else:
            self._numbers = arrangement.apply(enumerate(self._all_rows))
            self._loaded_rows = [self._all_rows[number] for number in self._numbers]
        self.endResetModel()
        self.arranged.emit()

    def row_number(self, row: int) -> int:
        """Place of a shown row in the sheet, counted from 0."""
        return row if self._numbers is None else self._numbers[row]

    # -- cells -------------------------------------------------------------

    def cell_text(self, row: int, col: int) -> Optional[str]:
        """Value of a cell, or ``None`` while it is being read."""
        if not 0 <= row < len(self._loaded_rows):
            return ""
        cells = self._loaded_rows[row]
        return cells[col] if 0 <= col < len(cells) else ""

    def header_cells(self) -> list[str]:
        """The first row of the sheet, which usually names the columns."""
        return self._all_rows[0] if self._all_rows else []

    def walk_shown(self, positions: Sequence[range], check: Callable[[], None]) -> Iterator[tuple[int, list[str]]]:
        """Shown rows at *positions* with their cells. Safe on a worker."""
        rows = self._loaded_rows
        for span in positions:
            for count, row in enumerate(span):
                if count % 1024 == 0:
                    check()
                if row < len(rows):
                    yield row, rows[row]

    def longest_texts(self, column: int, *, rows: int = 200, count: int = 4) -> list[str]:
        """The *count* longest first lines in *column* among the first *rows* rows."""
        texts = (row[column][:200].split("\n", 1)[0]
                 for row in self._loaded_rows[:rows] if column < len(row))
        return heapq.nlargest(count, texts, key=len)

    def _pull_next_row(self) -> Optional[list[str]]:
        """Advance the iterator by one row, distinguishing normal EOF from errors."""
        try:
            raw = next(self._iterator)
            return [str(c) if c is not None else "" for c in raw]
        except StopIteration:
            self._has_more = False
            return None
        except Exception as exc:
            _log.warning("Spreadsheet iterator failed: %s", exc)
            self._has_more = False
            self.last_error = str(exc)
            self.load_error.emit(str(exc))
            return None

    def _read_next_batch(self) -> list[list[str]]:
        """Prepare a bounded batch without changing the model's public dimensions."""
        if not self._has_more:
            return []

        rows: list[list[str]] = []
        while self._has_more and len(rows) < self._batch_size:
            if self._peek is not None:
                row = self._peek
                self._peek = None
            else:
                row = self._pull_next_row()
                if row is None:
                    break

            rows.append(row)

        # Check if there's any remaining row to set _has_more accurately
        if self._has_more and self._peek is None:
            self._peek = self._pull_next_row()

        return rows

    def close(self) -> None:
        """Close underlying generator and release any file handles."""
        self._has_more = False
        if hasattr(self._iterator, "close"):
            try:
                self._iterator.close()
            except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                _log.debug("Failed to close spreadsheet row iterator: %s", exc)

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0
        return len(self._loaded_rows)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0
        return self._col_count

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None

        row = index.row()
        col = index.column()
        if row >= len(self._loaded_rows):
            return None

        row_data = self._loaded_rows[row]
        val = row_data[col] if col < len(row_data) else ""
        if self._show_formulas:
            val = self.get_formula(row, col) or val
        return cell_data(val, role)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if self._headers and 0 <= section < len(self._headers):
                return self._headers[section]
            return column_letters(section)
        return str(self.row_number(section) + 1) if section < self.rowCount() else None

    def canFetchMore(self, parent: QModelIndex = _INVALID_INDEX) -> bool:
        if parent.isValid():
            return False
        return self._has_more and not self._fetching and self._numbers is None

    def fetchMore(self, parent: QModelIndex = _INVALID_INDEX) -> None:
        if parent.isValid() or not self.canFetchMore():
            return

        # Views can request more data synchronously from insertion callbacks.
        self._fetching = True
        try:
            rows = self._read_next_batch()
            if not rows:
                return

            new_columns = max(self._col_count, max(map(len, rows), default=0))
            if new_columns > self._col_count:
                self.beginInsertColumns(QModelIndex(), self._col_count, new_columns - 1)
                self._col_count = new_columns
                self.endInsertColumns()

            old_count = len(self._loaded_rows)
            self.beginInsertRows(QModelIndex(), old_count, old_count + len(rows) - 1)
            self._loaded_rows.extend(rows)
            self.endInsertRows()
        finally:
            self._fetching = False
