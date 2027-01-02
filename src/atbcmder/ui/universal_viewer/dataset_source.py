"""Tables of columnar and scientific files, read one page at a time. Qt-free.

Each source opens its file again for every page, so nothing stays locked or in memory in between,
and may be used from any thread. The libraries are optional packages; see :mod:`.optional_package`.
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

#: Rows that are read and shown at once.
PAGE_ROWS = 1_000
#: Columns that are read and shown; files can have tens of thousands.
MAX_COLUMNS = 300
MAX_TABLES = 20_000
MAX_TEXT = 500

Check = Callable[[], None]
Row = tuple[str, ...]


class DatasetError(ValueError):
    """The file or table cannot be read; the message comes from the library or is translated."""


@dataclass
class DatasetColumn:
    """A column with what the file says about it; numbers are ``None`` where unknown."""

    name: str
    type: str
    compression: str = ""
    packed: int | None = None
    size: int | None = None
    nulls: int | None = None
    minimum: str = ""
    maximum: str = ""


@dataclass
class DatasetTable:
    """One table, or one array of an HDF5 file."""

    name: str
    columns: list[DatasetColumn]
    #: ``None`` if counting would mean reading everything, as for a view.
    rows: int | None
    #: Facts for the overview: an English label and the value; labels of the file's own start with ``@``.
    facts: list[tuple[str, str]] = field(default_factory=list)
    #: Why the rows cannot be shown, if they cannot.
    problem: str = ""
    page_rows: int = PAGE_ROWS
    #: Number of columns in the file if :attr:`columns` does not list them all.
    total_columns: int | None = None

    @property
    def column_count(self) -> int:
        return len(self.columns) if self.total_columns is None else self.total_columns


class DatasetSource(ABC):
    """A file with one or more tables."""

    def __init__(self, path: str) -> None:
        self.path = path
        #: Facts about the whole file.
        self.facts: list[tuple[str, str]] = []
        self.tables: list[DatasetTable] = []

    @abstractmethod
    def read_tables(self, check: Check) -> None:
        """Fill :attr:`tables` and :attr:`facts` without reading rows."""

    @abstractmethod
    def read_rows(self, number: int, start: int, check: Check) -> list[Row]:
        """One page of table *number* as text, from row *start*."""


def value_text(value: Any) -> str:
    """*value* for a table cell; long texts are cut."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.10g}"
    if isinstance(value, (bytes, bytearray, memoryview)):
        size = len(value)
        text = bytes(value[:64]).hex(" ")
        return f"{text}{' …' if size > 64 else ''} ({size:,} B)"
    text = str(value)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "…"


def rows_as_text(rows: Iterable[Iterable[Any]]) -> list[Row]:
    return [tuple(value_text(value) for value in row) for row in rows]


def open_dataset(path: str, check: Check) -> DatasetSource:
    """The tables of *path*; raises :class:`DatasetError` or ``MissingPackageError``."""
    extension = os.path.splitext(path)[1].lower()
    source: DatasetSource
    if extension == ".parquet":
        from .arrow_source import ParquetSource
        source = ParquetSource(path)
    elif extension in (".arrow", ".feather"):
        from .arrow_source import ArrowSource
        source = ArrowSource(path)
    elif extension == ".duckdb":
        from .duckdb_source import DuckDbSource
        source = DuckDbSource(path)
    else:
        from .hdf5_source import Hdf5Source
        source = Hdf5Source(path)
    source.read_tables(check)
    return source
