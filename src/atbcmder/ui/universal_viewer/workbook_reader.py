"""Workbook access for SpreadsheetPanel: one interface over several readers.

python-calamine reads the values of every supported format. openpyxl, xlrd and the
built-in ODF parser take over when it is missing or rejects a file. Calamine does not
expose formulas, so :func:`read_formulas` gets those separately.

Nothing here touches widgets; every function may run on a worker thread.
"""
from __future__ import annotations

import datetime as _dt
import logging
import threading
from typing import Any, Callable, Iterator

from .office_odf import parse_ods_workbook
from .ooxml_formulas import Formulas, read_ooxml_formulas

_log = logging.getLogger(__name__)

OOXML_EXTENSIONS = frozenset({".xlsx", ".xlsm", ".xltx", ".xltm"})
XLS_EXTENSIONS = frozenset({".xls", ".xlt"})
WORKBOOK_EXTENSIONS = OOXML_EXTENSIONS | XLS_EXTENSIONS | {".xlsb", ".ods"}
FORMULA_EXTENSIONS = OOXML_EXTENSIONS | {".ods"}

#: Rows searched for formulas.
MAX_FORMULA_ROWS = 5000


class MissingReaderError(ImportError):
    """No installed library can read this workbook format."""


def format_cell_value(value: Any) -> str:
    """Display text for a cell value from any reader."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    if isinstance(value, _dt.datetime):
        if value.time() == _dt.time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (_dt.date, _dt.time)):
        return value.isoformat()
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


class WorkbookReader:
    """An open workbook: sheet names and the display text of their cells."""

    sheet_names: list[str]

    def prepare(self, name: str) -> None:
        """Do the slow part of opening sheet *name*; may run on a worker thread."""

    def is_prepared(self, name: str) -> bool:
        """True when :meth:`rows` for *name* starts without a noticeable delay."""
        return True

    def rows(self, name: str) -> Iterator[list[str]]:
        raise NotImplementedError

    def close(self) -> None:
        """Release file handles and parsed sheets."""


class CalamineReader(WorkbookReader):
    """Reads .xlsx, .xlsm, .xlsb, .xls and .ods with python-calamine."""

    def __init__(self, filepath: str) -> None:
        from python_calamine import CalamineWorkbook, SheetTypeEnum

        self._book: Any = CalamineWorkbook.from_path(filepath)
        self.sheet_names = [
            meta.name for meta in self._book.sheets_metadata if meta.typ == SheetTypeEnum.WorkSheet
        ]
        self._sheets: dict[str, Any] = {}
        self._lock = threading.Lock()

    def prepare(self, name: str) -> None:
        with self._lock:
            if name not in self._sheets and self._book is not None:
                self._sheets[name] = self._book.get_sheet_by_name(name, load_merged_cells=False)

    def is_prepared(self, name: str) -> bool:
        return name in self._sheets

    def rows(self, name: str) -> Iterator[list[str]]:
        self.prepare(name)
        sheet = self._sheets.get(name)
        if sheet is None or sheet.start is None:
            return
        # Rows begin at the first used column; pad them so that columns keep their letters.
        padding = [""] * sheet.start[1]
        for row in sheet.iter_rows(preserve_errors=True):
            yield padding + [format_cell_value(cell) for cell in row]

    def close(self) -> None:
        self._book = None
        self._sheets = {}


class OpenpyxlReader(WorkbookReader):
    """Reads .xlsx and .xlsm with openpyxl, row by row."""

    def __init__(self, filepath: str) -> None:
        import openpyxl

        self._book: Any = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        self.sheet_names = [sheet.title for sheet in self._book.worksheets]

    def rows(self, name: str) -> Iterator[list[str]]:
        for row in self._book[name].iter_rows(values_only=True):
            yield [format_cell_value(cell) for cell in row]

    def close(self) -> None:
        self._book.close()


class XlrdReader(WorkbookReader):
    """Reads .xls with xlrd."""

    def __init__(self, filepath: str) -> None:
        import xlrd

        self._book: Any = xlrd.open_workbook(filepath)
        self.sheet_names = list(self._book.sheet_names())

    def rows(self, name: str) -> Iterator[list[str]]:
        sheet = self._book.sheet_by_name(name)
        for row in range(sheet.nrows):
            yield [xls_cell_text(self._book, sheet.cell(row, column)) for column in range(sheet.ncols)]

    def close(self) -> None:
        self._book.release_resources()


class OdsReader(WorkbookReader):
    """Reads .ods with the built-in ODF parser."""

    def __init__(self, filepath: str) -> None:
        self._sheets = {sheet.name: sheet for sheet in parse_ods_workbook(filepath)}
        self.sheet_names = list(self._sheets)

    def rows(self, name: str) -> Iterator[list[str]]:
        return iter(self._sheets[name].rows)

    def close(self) -> None:
        self._sheets = {}


def _fallback_reader(ext: str) -> Callable[[str], WorkbookReader]:
    if ext in OOXML_EXTENSIONS:
        return OpenpyxlReader
    if ext in XLS_EXTENSIONS:
        return XlrdReader
    if ext == ".ods":
        return OdsReader
    raise MissingReaderError(ext)


def open_workbook(filepath: str, ext: str) -> WorkbookReader:
    """Open *filepath* and prepare its first sheet.

    Raises :class:`MissingReaderError` when no installed library reads *ext*, and the
    reader's own exception when the file is damaged.
    """
    try:
        reader: WorkbookReader = CalamineReader(filepath)
        if reader.sheet_names:
            reader.prepare(reader.sheet_names[0])
        return reader
    except ImportError:
        pass
    except Exception as exc:
        if ext == ".xlsb":  # nothing else reads it
            raise
        _log.debug("Calamine could not open %s, trying the older reader: %s", filepath, exc)
    try:
        return _fallback_reader(ext)(filepath)
    except ImportError as exc:
        raise MissingReaderError(ext) from exc


def read_formulas(
    filepath: str,
    ext: str,
    sheet_name: str,
    *,
    max_rows: int = MAX_FORMULA_ROWS,
    check: Callable[[], None] = lambda: None,
) -> Formulas:
    """Formulas of a sheet by zero-based (row, column).

    Empty for formats whose formulas no reader exposes. *check* may raise to stop early.
    """
    if ext == ".ods":
        for sheet in parse_ods_workbook(filepath):
            if sheet.name == sheet_name:
                return dict(sheet.formulas)
        return {}
    if ext not in OOXML_EXTENSIONS:
        return {}

    return read_ooxml_formulas(filepath, sheet_name, max_rows=max_rows, check=check)
