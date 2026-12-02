"""SpreadsheetPanel — High-performance spreadsheet viewer for CSV, TSV, XLSX, and XLS."""
from __future__ import annotations

import codecs
import csv
import logging
import os
import re
import stat
import warnings
import zipfile
from typing import Any, Iterator, Optional, Sequence

from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTabBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .search_bar import ViewerSearchBar
from .document_search import compile_query
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)
_NUMERIC_RE = re.compile(r"^-?\$?\d+([.,]\d+)?%?$")
_INVALID_INDEX = QModelIndex()


def _col_idx_to_letter(col_idx: int) -> str:
    """Convert a 0-indexed column index to Excel column name (0 -> 'A', 27 -> 'AB')."""
    result = []
    col_idx += 1
    while col_idx > 0:
        col_idx, remainder = divmod(col_idx - 1, 26)
        result.append(chr(65 + remainder))
    return "".join(reversed(result))


_SNIFF_BYTES = 16384
_SNIFF_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "latin1")


#: Largest single CSV field accepted (the stdlib default of 128 KiB rejects
#: legitimate exports with long text cells).
CSV_FIELD_LIMIT = 64 * 1024 * 1024


def raise_csv_field_limit() -> int:
    """Raise ``csv.field_size_limit`` to CSV_FIELD_LIMIT (never lowering it)."""
    current = csv.field_size_limit()
    if current < CSV_FIELD_LIMIT:
        csv.field_size_limit(CSV_FIELD_LIMIT)
    return csv.field_size_limit()


def format_cell_value(value: Any) -> str:
    """Display text for an openpyxl / xlrd cell value."""
    import datetime as _dt
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, _dt.datetime):
        if value.time() == _dt.time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (_dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return str(value)


def xls_cell_text(book: Any, cell: Any) -> str:
    """Decode an xlrd cell: dates, integers, booleans and error codes included."""
    import xlrd
    ctype = cell.ctype
    if ctype == xlrd.XL_CELL_DATE:
        try:
            return format_cell_value(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode))
        except (ValueError, OverflowError, xlrd.xldate.XLDateError):
            return format_cell_value(cell.value)
    if ctype == xlrd.XL_CELL_BOOLEAN:
        return "TRUE" if cell.value else "FALSE"
    if ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(cell.value, "#ERR")
    if ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return ""
    return format_cell_value(cell.value)


def sniff_encoding(sample: bytes, truncated: bool) -> str:
    """Guess the text encoding of *sample*, the first bytes of a file.

    When *truncated* is set the sample may end inside a multibyte character,
    so an incomplete trailing sequence is not treated as a decoding error.
    """
    for enc in _SNIFF_ENCODINGS:
        try:
            codecs.getincrementaldecoder(enc)().decode(sample, final=not truncated)
        except UnicodeDecodeError:
            continue
        return enc
    return "latin1"


class VirtualSpreadsheetModel(QAbstractTableModel):
    """Virtual table model with lazy incremental row loading via canFetchMore / fetchMore."""

    load_error = Signal(str)

    def __init__(
        self,
        row_generator: Iterator[Sequence[Any]],
        batch_size: int = 500,
        headers: Optional[Sequence[str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._iterator: Iterator[Sequence[Any]] = iter(row_generator)
        self._batch_size: int = max(50, batch_size)
        self._headers: Optional[list[str]] = list(headers) if headers is not None else None
        self._loaded_rows: list[list[str]] = []
        self._col_count: int = len(self._headers) if self._headers else 0
        self._has_more: bool = True
        self._peek: Optional[list[str]] = None
        self._fetching: bool = False
        self.last_error: Optional[str] = None

        # The initial batch is built before any view observes the model.
        self._loaded_rows = self._read_next_batch()
        self._col_count = max(self._col_count, max(map(len, self._loaded_rows), default=0))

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

        if role == Qt.ItemDataRole.DisplayRole:
            return val

        if role == Qt.ItemDataRole.ToolTipRole:
            if len(val) > 25 or "\n" in val:
                return val
            return None

        if role == Qt.ItemDataRole.TextAlignmentRole:
            # Check if numeric for right alignment
            stripped = val.strip()
            if stripped and _NUMERIC_RE.match(stripped):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        return None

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
            return _col_idx_to_letter(section)
        return str(section + 1)

    def canFetchMore(self, parent: QModelIndex = _INVALID_INDEX) -> bool:
        if parent.isValid():
            return False
        return self._has_more and not self._fetching

    def fetchMore(self, parent: QModelIndex = _INVALID_INDEX) -> None:
        if parent.isValid() or not self._has_more or self._fetching:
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


class SpreadsheetPanel(BaseViewerPanel):
    """Panel providing grid spreadsheet view for CSV, TSV, XLSX, and XLS files."""

    SUPPORTED_EXTENSIONS = frozenset({".csv", ".tsv", ".xlsx", ".xls"})
    REQUIRED_PACKAGES = ["openpyxl"]
    MAX_SEARCH_ROWS: int = 200_000

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS | ViewerCapabilities.EDIT_HANDOFF

    #: Size cap for .xlsx/.xls workbooks, which are parsed in one go.
    MAX_WORKBOOK_SIZE: int = 50 * 1024 * 1024
    SEARCH_DEBOUNCE_MS: int = 200

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._current_wb = None
        self._current_xls_book = None
        self._updating_theme: bool = False
        self._theme_connected: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error / Notification banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ErrorBanner")
        banner_layout = QHBoxLayout(self.error_banner)
        banner_layout.setContentsMargins(*insets("md", "xs"))
        self.error_label = QLabel(self.error_banner)
        banner_layout.addWidget(self.error_label)
        banner_layout.addStretch()
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Central Table View
        self.table_view = QTableView(self)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table_view.horizontalHeader().sectionDoubleClicked.connect(self._on_header_double_clicked)
        self.table_view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table_view.verticalHeader().setDefaultSectionSize(24)
        layout.addWidget(self.table_view)

        # 3. Bottom Bar: Sheet Tabs and Status
        self.bottom_bar = QWidget(self)
        self.bottom_bar.setObjectName("SpreadsheetBottomBar")
        bottom_bar_layout = QHBoxLayout(self.bottom_bar)
        bottom_bar_layout.setContentsMargins(*insets("xs", "xxs"))
        bottom_bar_layout.setSpacing(space("md"))

        self.tab_bar = QTabBar(self.bottom_bar)
        self.tab_bar.setDrawBase(False)
        self.tab_bar.currentChanged.connect(self._on_sheet_tab_changed)
        bottom_bar_layout.addWidget(self.tab_bar)

        bottom_bar_layout.addStretch()
        self.status_label = QLabel(self.bottom_bar)
        bottom_bar_layout.addWidget(self.status_label)

        layout.addWidget(self.bottom_bar)

        # 4. Search bar (Ctrl+F)
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        # Typing re-searches after a short pause instead of on every keystroke.
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(self.SEARCH_DEBOUNCE_MS)
        self._search_debounce.timeout.connect(
            lambda: self._find_cell(self.search_bar.search_input.text(), forward=True))
        self.search_bar.search_text_changed.connect(lambda _t: self._search_debounce.start())
        self.search_bar.options_changed.connect(lambda *_: self._search_debounce.start())
        self.search_bar.find_next_requested.connect(lambda: self._find_cell(self.search_bar.search_input.text(), forward=True))
        self.search_bar.find_prev_requested.connect(lambda: self._find_cell(self.search_bar.search_input.text(), forward=False))
        self.search_bar.closed.connect(self._on_search_closed)
        layout.addWidget(self.search_bar)

        # Shortcuts
        self._copy_shortcut = QShortcut(QKeySequence.StandardKey.Copy, self.table_view)
        self._copy_shortcut.activated.connect(self.copy_selection_to_clipboard)

        self._apply_theme()
        self._connect_theme_signal()

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _apply_theme(self) -> None:
        """Apply theme-aware colors to error banner and bottom status bar."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            if dark:
                err_bg, err_border, err_fg = "#3b3016", "#6e5620", "#ffd666"
                bar_bg, bar_border, status_fg = "#1e1e20", "#3a3d42", "#a7a7ad"
            else:
                err_bg, err_border, err_fg = "#fff3cd", "#ffeeba", "#856404"
                bar_bg, bar_border, status_fg = "#fbfbfd", "#d0d7de", "#57606a"

            self.error_banner.setStyleSheet(
                f"QFrame#ErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; padding: 4px; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.bottom_bar.setStyleSheet(
                f"QWidget#SpreadsheetBottomBar {{ background-color: {bar_bg}; border-top: 1px solid {bar_border}; }}"
            )
            self.status_label.setStyleSheet(f"color: {status_fg}; font-size: {font_px('caption')}px; background: transparent;")
        finally:
            self._updating_theme = False

    def _connect_theme_signal(self) -> None:
        if self._theme_connected:
            return
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

    def _disconnect_theme_signal(self) -> None:
        if not self._theme_connected:
            return
        self._theme_connected = False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def closeEvent(self, event) -> None:
        self._disconnect_theme_signal()
        super().closeEvent(event)

    def _clear_tabs(self) -> None:
        while self.tab_bar.count() > 0:
            self.tab_bar.removeTab(0)

    def load(self, filepath: str) -> None:
        """Load tabular data from the given file."""
        self.filepath = filepath
        self.cleanup()
        self._connect_theme_signal()
        self._is_loaded = True
        self.error_banner.hide()
        self._clear_tabs()
        self.status_label.setText("")

        if os.path.lexists(filepath):
            try:
                st = os.stat(filepath)
                if not stat.S_ISREG(st.st_mode):
                    self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
                    self._load_empty_model()
                    return
            except OSError:  # Let the workbook loader report its own error.
                pass

        ext = os.path.splitext(filepath)[1].lower()
        if ext in {".xlsx", ".xls"}:
            try:
                size = os.path.getsize(filepath)
            except OSError:
                size = 0
            if size > self.MAX_WORKBOOK_SIZE:
                # Workbooks are parsed as a whole; CSV/TSV stream and have no cap.
                self._show_error(safe_tr(
                    "This workbook is too large to preview (%.0f MB; limit %.0f MB).",
                    size / (1024 * 1024), self.MAX_WORKBOOK_SIZE / (1024 * 1024)))
                self._load_empty_model()
                return
        try:
            if ext in {".csv", ".tsv"}:
                self._load_csv(filepath, ext == ".tsv")
            elif ext == ".xlsx":
                self._load_xlsx(filepath)
            elif ext == ".xls":
                self._load_xls(filepath)
            else:
                self._load_csv(filepath, False)
        except zipfile.BadZipFile:
            self._show_error(tr("File is corrupted or not a valid archive."))
            self._load_empty_model()
        except Exception as e:
            self._show_error(safe_tr("Error loading spreadsheet: %s", str(e)))
            self._load_empty_model()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _on_header_double_clicked(self, logical_index: int) -> None:
        """Auto-fit clicked column with bounds [60px, 600px]."""
        self.table_view.resizeColumnToContents(logical_index)
        w = self.table_view.columnWidth(logical_index)
        if w < 60:
            self.table_view.setColumnWidth(logical_index, 60)
        elif w > 600:
            self.table_view.setColumnWidth(logical_index, 600)

    def _on_model_load_error(self, message: str) -> None:
        """Surface unexpected iterator failures from VirtualSpreadsheetModel."""
        self._show_error(safe_tr("Error loading spreadsheet: %s", message))

    def _set_model(self, model: Optional[VirtualSpreadsheetModel]) -> None:
        """Replace the view's model and release this panel's retired resources."""
        old_model = self.table_view.model()
        if old_model is model:
            return
        old_selection = self.table_view.selectionModel()

        # Detach first: Qt does not delete replaced models/selection models.
        self.table_view.setModel(model)
        if old_selection is not None and old_selection.parent() is self.table_view:
            old_selection.deleteLater()
        if isinstance(old_model, VirtualSpreadsheetModel) and old_model.parent() is self:
            # Models created by this panel are not shared with other views.
            old_model.close()
            old_model.deleteLater()

        if isinstance(model, VirtualSpreadsheetModel):
            model.load_error.connect(self._on_model_load_error)
            if model.last_error:
                self._on_model_load_error(model.last_error)

        sel_model = self.table_view.selectionModel()
        if sel_model:
            sel_model.selectionChanged.connect(self._on_selection_changed)

        self._auto_fit_columns()
        self._update_status()

    def _on_selection_changed(self, selected=None, deselected=None) -> None:
        self._update_status()

    def _load_empty_model(self) -> None:
        model = VirtualSpreadsheetModel(iter([]), parent=self)
        self._set_model(model)

    def _load_csv(self, filepath: str, is_tsv: bool = False) -> None:
        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._load_empty_model()
            return

        # Sniff encoding
        with open(filepath, "rb") as f:
            raw_head = f.read(_SNIFF_BYTES + 1)
        truncated = len(raw_head) > _SNIFF_BYTES
        raw_head = raw_head[:_SNIFF_BYTES]
        encoding = sniff_encoding(raw_head, truncated)

        # Sniff delimiter
        delimiter = "\t" if is_tsv else ","
        try:
            sample_text = raw_head.decode(encoding, errors="ignore")
            if not is_tsv and sample_text:
                dialect = csv.Sniffer().sniff(sample_text[:4096], delimiters=",;\t|")
                delimiter = dialect.delimiter
        except Exception:
            delimiter = "\t" if is_tsv else ","

        raise_csv_field_limit()

        def csv_generator() -> Iterator[list[str]]:
            with open(filepath, "r", encoding=encoding, errors="replace", newline="") as f:
                reader = csv.reader(f, delimiter=delimiter)
                for row in reader:
                    yield row

        model = VirtualSpreadsheetModel(csv_generator(), batch_size=500, parent=self)
        self._set_model(model)

    def _load_xlsx(self, filepath: str) -> None:
        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._load_empty_model()
            return

        import openpyxl

        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        self._current_wb = wb
        sheet_names = wb.sheetnames
        if not sheet_names:
            self._load_empty_model()
            return

        for name in sheet_names:
            self.tab_bar.addTab(name)

        self._switch_to_sheet(sheet_names[0])

    def _switch_to_sheet(self, sheet_name: str) -> None:
        if not self._current_wb:
            return

        ws = self._current_wb[sheet_name]

        def sheet_generator() -> Iterator[list[str]]:
            for row in ws.iter_rows(values_only=True):
                yield [format_cell_value(cell) for cell in row]

        model = VirtualSpreadsheetModel(sheet_generator(), batch_size=500, parent=self)
        self._set_model(model)

    def _switch_to_xls_sheet(self, sheet_idx: int) -> None:
        if not self._current_xls_book:
            return

        book = self._current_xls_book
        sheet = book.sheet_by_index(sheet_idx)

        def xls_gen() -> Iterator[list[str]]:
            for r in range(sheet.nrows):
                yield [xls_cell_text(book, sheet.cell(r, c)) for c in range(sheet.ncols)]

        model = VirtualSpreadsheetModel(xls_gen(), batch_size=500, parent=self)
        self._set_model(model)

    def _on_sheet_tab_changed(self, index: int) -> None:
        if index < 0:
            return
        if self._current_wb:
            sheet_names = self._current_wb.sheetnames
            if 0 <= index < len(sheet_names):
                self._switch_to_sheet(sheet_names[index])
        elif self._current_xls_book:
            if 0 <= index < self._current_xls_book.nsheets:
                self._switch_to_xls_sheet(index)

    def _load_xls(self, filepath: str) -> None:
        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._load_empty_model()
            return

        try:
            import xlrd

            book = xlrd.open_workbook(filepath)
            self._current_xls_book = book
            for name in book.sheet_names():
                self.tab_bar.addTab(name)

            self._switch_to_xls_sheet(0)
        except ImportError:
            self._show_error(
                tr("Legacy Excel (XLS) preview requires 'xlrd' library. Please convert to XLSX.")
            )
            self._load_empty_model()

    def _auto_fit_columns(self) -> None:
        """Size columns based on first batch of loaded data."""
        model = self.table_view.model()
        if not model:
            return
        cols = min(model.columnCount(), 50)
        for c in range(cols):
            self.table_view.resizeColumnToContents(c)
            # Minimum width constraint
            if self.table_view.columnWidth(c) < 60:
                self.table_view.setColumnWidth(c, 60)
            elif self.table_view.columnWidth(c) > 300:
                self.table_view.setColumnWidth(c, 300)

    def _update_status(self, model: Optional[VirtualSpreadsheetModel] = None) -> None:
        """Update status label with active selection coordinates or overall dimensions."""
        if model is None:
            m = self.table_view.model()
            if isinstance(m, VirtualSpreadsheetModel):
                model = m
            else:
                self.status_label.setText("")
                return

        rows = model.rowCount()
        cols = model.columnCount()
        base_status = safe_tr("%d rows, %d columns", rows, cols)

        sel_model = self.table_view.selectionModel()
        if not sel_model or not sel_model.hasSelection():
            self.status_label.setText(base_status)
            return

        indexes = sel_model.selectedIndexes()
        if not indexes:
            self.status_label.setText(base_status)
            return

        if len(indexes) == 1:
            idx = indexes[0]
            cell_name = f"{_col_idx_to_letter(idx.column())}{idx.row() + 1}"
            raw_val = str(idx.data() or "").replace("\r\n", " ").replace("\n", " ").strip()
            if len(raw_val) > 30:
                val_repr = f' = "{raw_val[:30]}..."'
            elif raw_val:
                val_repr = f' = "{raw_val}"'
            else:
                val_repr = ""
            cell_info = safe_tr("Cell %s%s", cell_name, val_repr)
            self.status_label.setText(f"{cell_info}  |  {base_status}")
        else:
            rows_sel = {idx.row() for idx in indexes}
            cols_sel = {idx.column() for idx in indexes}
            min_r, max_r = min(rows_sel), max(rows_sel)
            min_c, max_c = min(cols_sel), max(cols_sel)
            top_left = f"{_col_idx_to_letter(min_c)}{min_r + 1}"
            bottom_right = f"{_col_idx_to_letter(max_c)}{max_r + 1}"
            num_rows = max_r - min_r + 1
            num_cols = max_c - min_c + 1
            num_cells = len(indexes)
            range_info = safe_tr(
                "Selected %s:%s (%d × %d, %d cells)",
                top_left,
                bottom_right,
                num_rows,
                num_cols,
                num_cells,
            )
            self.status_label.setText(f"{range_info}  |  {base_status}")

    def copy_selection_to_clipboard(self) -> None:
        """Copy current selection to clipboard formatted as Tab-Separated Values (TSV)."""
        selection = self.table_view.selectionModel()
        if not selection or not selection.hasSelection():
            return

        indexes = selection.selectedIndexes()
        if not indexes:
            return

        rows = sorted({idx.row() for idx in indexes})
        cols = sorted({idx.column() for idx in indexes})

        grid: dict[tuple[int, int], str] = {}
        for idx in indexes:
            grid[(idx.row(), idx.column())] = str(idx.data() or "")

        lines = []
        for r in rows:
            line_vals = [grid.get((r, c), "") for c in cols]
            lines.append("\t".join(line_vals))

        tsv_data = "\n".join(lines)
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(tsv_data)

    def show_search_bar(self) -> None:
        """Display bottom search bar for finding text in table cells."""
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.table_view.setFocus()

    def _find_cell(self, text: str, forward: bool = True) -> None:
        """Locate and select matching cells across loaded and lazily buffered rows."""
        self._search_debounce.stop()
        if not text:
            self.search_bar.set_match_info(0, 0)
            return
        try:
            pattern = compile_query(text, case_sensitive=self.search_bar.case_sensitive,
                                    whole_word=self.search_bar.whole_word,
                                    is_regex=self.search_bar.is_regex)
        except re.error as exc:
            self.search_bar.set_match_info(0, 0)
            self.search_bar.set_regex_error(str(exc))
            return

        model = self.table_view.model()
        if not isinstance(model, VirtualSpreadsheetModel):
            self.search_bar.set_match_info(0, 0)
            return

        # Fetch remaining unloaded rows so search does not miss cells beyond the initial batch.
        before_rows = model.rowCount()
        while model.canFetchMore() and model.rowCount() < self.MAX_SEARCH_ROWS:
            model.fetchMore()
        if model.rowCount() != before_rows:
            self._update_status(model)

        if not model._loaded_rows:
            self.search_bar.set_match_info(0, 0)
            return

        matches: list[tuple[int, int]] = []
        for r_idx, row in enumerate(model._loaded_rows):
            for c_idx, cell_val in enumerate(row):
                if pattern.search(cell_val):
                    matches.append((r_idx, c_idx))

        if not matches:
            self.search_bar.set_match_info(0, 0)
            return

        curr_idx = self.table_view.currentIndex()
        curr_pos = (curr_idx.row(), curr_idx.column()) if curr_idx.isValid() else (-1, -1)

        target = None
        target_pos_in_matches = 0
        if forward:
            for m_idx, pos in enumerate(matches):
                if pos > curr_pos:
                    target = pos
                    target_pos_in_matches = m_idx + 1
                    break
            if target is None:
                target = matches[0]
                target_pos_in_matches = 1
        else:
            for m_idx in range(len(matches) - 1, -1, -1):
                pos = matches[m_idx]
                if pos < curr_pos:
                    target = pos
                    target_pos_in_matches = m_idx + 1
                    break
            if target is None:
                target = matches[-1]
                target_pos_in_matches = len(matches)

        self.search_bar.set_match_info(target_pos_in_matches, len(matches))
        idx = model.index(target[0], target[1])
        self.table_view.setCurrentIndex(idx)
        self.table_view.scrollTo(idx)

    def cleanup(self) -> None:
        super().cleanup()
        self._disconnect_theme_signal()
        # Close the row iterator before closing the workbook it reads from.
        self._set_model(None)
        if self._current_wb:
            try:
                self._current_wb.close()
            except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                _log.debug("Failed to close workbook: %s", exc)
            self._current_wb = None
        if self._current_xls_book:
            try:
                self._current_xls_book.release_resources()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                _log.debug("Failed to release XLS workbook resources: %s", exc)
            self._current_xls_book = None

    def retranslate_ui(self) -> None:
        self.search_bar.retranslate_ui()
        self._update_status()
