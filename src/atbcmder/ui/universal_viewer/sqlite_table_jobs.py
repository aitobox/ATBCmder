"""Background readers of the SQLite data grid: table load, quick find, and row counts."""
from __future__ import annotations

import logging
import re
import sqlite3
import threading
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from PySide6.QtCore import QObject, QRunnable, Signal

from .document_search import compile_query
from .sqlite_export import build_table_select_sql
from .sqlite_jobs import ReadOnlyJob
from .sqlite_model import format_cell_value
from .sqlite_query_builder import FilterCondition, RowLocator, SortSpec, build_count_sql
from .sqlite_readonly import open_read_only, quote_sqlite_identifier

_log = logging.getLogger(__name__)

ROW_COUNT_UNKNOWN = -1  # count failed (e.g. a broken view)
ROW_COUNT_PENDING = -2  # still being counted in the background

#: Tables with fewer rows are counted so fast that an estimate would only flicker.
MIN_ESTIMATED_ROWS = 100_000

#: Maximum matching rows materialized by a full-table background search.
MAX_TABLE_SEARCH_ROWS = 20_000


@dataclass(frozen=True)
class TableQuery:
    """Filters, sort order, and row identity used to read one table."""

    conditions: tuple[FilterCondition, ...] = ()
    raw_where: str = ""
    sorts: tuple[SortSpec, ...] = ()
    locator: Optional[RowLocator] = None

    @property
    def is_filtered(self) -> bool:
        return bool(self.conditions or self.raw_where)

    @property
    def key_width(self) -> int:
        """Number of row-key columns before the table's own columns in each result row."""
        return len(self.locator.columns) if self.locator else 0

    def select_arguments(self) -> dict[str, Any]:
        return {
            "conditions": self.conditions, "raw_where": self.raw_where,
            "sorts": self.sorts, "locator": self.locator,
        }


class _TableLoadSignals(QObject):
    loaded = Signal(int, object)  # (generation, _TableLoadResult)
    failed = Signal(int, str)


class _TableLoadResult:
    __slots__ = ("conn", "cursor", "headers", "first_rows")

    def __init__(self, conn: sqlite3.Connection, cursor: sqlite3.Cursor,
                 headers: list[str], first_rows: list[tuple]) -> None:
        self.conn = conn
        self.cursor = cursor
        self.headers = headers
        self.first_rows = first_rows


class _TableLoadRunnable(QRunnable):
    """Runs the table query and reads the first batch on a pool thread."""

    def __init__(
        self,
        filepath: str,
        table: str,
        generation: int,
        batch: int,
        query: TableQuery = TableQuery(),  # noqa: B008 - immutable
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _TableLoadSignals()
        self._filepath = filepath
        self._table = table
        self._generation = generation
        self._batch = batch
        self._query = query
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                try:
                    self._conn.interrupt()
                except sqlite3.Error:
                    pass

    def run(self) -> None:
        conn: Optional[sqlite3.Connection] = None
        cur: Optional[sqlite3.Cursor] = None
        try:
            with self._lock:
                if self._cancelled:
                    return
                conn = open_read_only(self._filepath).connection
                self._conn = conn
            cur = conn.cursor()
            sql, params = build_table_select_sql(self._table, **self._query.select_arguments())
            cur.execute(sql, params)
            headers = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(self._batch)
        except (sqlite3.Error, ValueError) as exc:
            if cur is not None:
                try:
                    cur.close()
                except sqlite3.Error:
                    pass
            with self._lock:
                self._conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            if not self._cancelled:
                self.signals.failed.emit(self._generation, str(exc))
            return
        with self._lock:
            cancelled = self._cancelled
            self._conn = None
        if cancelled:
            try:
                cur.close()
            except sqlite3.Error:
                pass
            try:
                conn.close()
            except sqlite3.Error:
                pass
            return
        try:
            self.signals.loaded.emit(self._generation, _TableLoadResult(conn, cur, headers, rows))
        except RuntimeError:
            try:
                cur.close()
            except sqlite3.Error:
                pass
            try:
                conn.close()
            except sqlite3.Error:
                pass


class _TableSearchSignals(QObject):
    finished = Signal(int, object)  # (generation, _TableSearchResult)
    failed = Signal(int, str)


class _TableSearchResult:
    __slots__ = ("headers", "rows", "match_cells", "truncated")

    def __init__(
        self,
        headers: list[str],
        rows: list[tuple[Any, ...]],
        match_cells: list[tuple[int, int]],
        truncated: bool = False,
    ) -> None:
        self.headers = headers
        self.rows = rows
        self.match_cells = match_cells
        self.truncated = truncated


class _TableSearchRunnable(QRunnable):
    """Full-table parameterized background ``LIKE`` search with generation & interrupt cancel.

    Result rows keep their leading row-key columns; headers and match cells do not count them.
    """

    def __init__(
        self,
        filepath: str,
        table: str,
        columns: Sequence[str],
        query: str,
        generation: int,
        *,
        case_sensitive: bool = False,
        whole_word: bool = False,
        is_regex: bool = False,
        table_query: TableQuery = TableQuery(),  # noqa: B008 - immutable
        max_rows: int = MAX_TABLE_SEARCH_ROWS,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _TableSearchSignals()
        self._filepath = filepath
        self._table = table
        self._columns = list(columns)
        self._query = query
        self._generation = generation
        self._case_sensitive = case_sensitive
        self._whole_word = whole_word
        self._is_regex = is_regex
        self._table_query = table_query
        self._max_rows = max_rows
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                try:
                    self._conn.interrupt()
                except sqlite3.Error:
                    pass

    def run(self) -> None:
        try:
            pattern = compile_query(
                self._query,
                case_sensitive=self._case_sensitive,
                whole_word=self._whole_word,
                is_regex=self._is_regex,
            )
        except re.error as exc:
            self.signals.failed.emit(self._generation, f"regex:{exc}")
            return

        conn: Optional[sqlite3.Connection] = None
        cur: Optional[sqlite3.Cursor] = None
        try:
            with self._lock:
                if self._cancelled:
                    return
                conn = open_read_only(self._filepath).connection
                self._conn = conn

            cur = conn.cursor()
            cols = list(self._columns)
            if not cols:
                probe = conn.execute(f"SELECT * FROM {quote_sqlite_identifier(self._table)} LIMIT 0")
                cols = [d[0] for d in probe.description] if probe.description else []
                probe.close()

            # Use SQLite parameterized LIKE pre-filter for non-regex searches so
            # SQLite filters across the entire table instead of only loaded rows.
            like_query = None if self._is_regex else self._query
            sql, params = build_table_select_sql(
                self._table,
                cols,
                search_text=like_query,
                **self._table_query.select_arguments(),
            )
            cur.execute(sql, params)
            skip = self._table_query.key_width
            headers = [d[0] for d in cur.description][skip:] if cur.description else cols
            rows: list[tuple[Any, ...]] = []
            match_cells: list[tuple[int, int]] = []
            truncated = False

            while True:
                if self._cancelled:
                    return
                batch = cur.fetchmany(500)
                if not batch:
                    break
                for raw_row in batch:
                    if self._cancelled:
                        return
                    row_matches: list[int] = []
                    for c_idx, cell in enumerate(raw_row[skip:]):
                        disp = format_cell_value(cell)
                        if pattern.search(disp):
                            row_matches.append(c_idx)
                    # If SQLite LIKE matched a row (e.g. case-insensitive) but
                    # case_sensitive/whole_word/regex didn't match, skip the row.
                    if not row_matches:
                        continue
                    if len(rows) >= self._max_rows:
                        truncated = True
                        break
                    r_idx = len(rows)
                    rows.append(tuple(raw_row))
                    for c_idx in row_matches:
                        match_cells.append((r_idx, c_idx))
                if truncated:
                    break

            if not self._cancelled:
                self.signals.finished.emit(
                    self._generation,
                    _TableSearchResult(headers, rows, match_cells, truncated),
                )
        except sqlite3.OperationalError as exc:
            if not self._cancelled and "interrupted" not in str(exc).lower():
                self.signals.failed.emit(self._generation, str(exc))
        except sqlite3.Error as exc:
            if not self._cancelled:
                self.signals.failed.emit(self._generation, str(exc))
        finally:
            if cur is not None:
                try:
                    cur.close()
                except sqlite3.Error:
                    pass
            with self._lock:
                self._conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass


def estimate_row_counts(conn: sqlite3.Connection, names: Sequence[str]) -> dict[str, int]:
    """Rough row counts of large tables, without reading the tables.

    They come from the statistics that ``ANALYZE`` left, or from the range of the row
    numbers, which is too high after deletions. Views and small tables are left out.
    """
    wanted = set(names)
    counts: dict[str, int] = {}
    try:
        for table, stat in conn.execute("SELECT tbl, stat FROM sqlite_stat1"):
            if table in wanted and (first := str(stat or "").split(" ", 1)[0]).isdecimal():
                counts[table] = max(counts.get(table, 0), int(first))
    except sqlite3.Error:  # never analyzed
        pass
    for name in names:
        if name in counts:
            continue
        table = quote_sqlite_identifier(name)
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone():
                continue
            low = conn.execute(f"SELECT min(rowid) FROM {table}").fetchone()[0]
            high = conn.execute(f"SELECT max(rowid) FROM {table}").fetchone()[0]
        except sqlite3.Error:  # WITHOUT ROWID
            continue
        if isinstance(low, int) and isinstance(high, int):
            counts[name] = high - low + 1
    return {name: count for name, count in counts.items() if count >= MIN_ESTIMATED_ROWS}


class _RowCountSignals(QObject):
    estimated = Signal(int, object)  # (generation, {object name: rough row count})
    counted = Signal(int, str, int)  # (generation, object name, row count)


class _RowCountRunnable(QRunnable):
    """Count rows of each table/view on a pool thread using its own connection.

    ``count(*)`` scans the whole table, so large databases would freeze the
    viewer if this ran during ``load()``.  :meth:`cancel` stops between
    objects and interrupts a running count.
    """

    def __init__(self, filepath: str, names: Sequence[str], generation: int) -> None:
        super().__init__()
        self.setAutoDelete(True)  # the pool owns it; cancel() only touches Python state
        self.signals = _RowCountSignals()
        self._filepath = filepath
        self._names = list(names)
        self._generation = generation
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                self._conn.interrupt()

    def run(self) -> None:
        with self._lock:
            if self._cancelled:
                return
            try:
                self._conn = open_read_only(self._filepath).connection
            except sqlite3.Error as exc:
                _log.debug("Row count connection failed for %s: %s", self._filepath, exc)
                self._conn = None
        conn = self._conn
        try:
            names = self._names
            if conn is not None:
                estimates = estimate_row_counts(conn, names)
                if self._cancelled:
                    return
                if estimates:
                    self.signals.estimated.emit(self._generation, estimates)
                    names = sorted(names, key=lambda name: estimates.get(name, 0))  # the quick ones first
            for name in names:
                if self._cancelled:
                    return
                count = ROW_COUNT_UNKNOWN
                if conn is not None:
                    try:
                        escaped_name = name.replace('"', '""')
                        row = conn.execute(f'SELECT count(*) FROM "{escaped_name}"').fetchone()
                        count = int(row[0]) if row else ROW_COUNT_UNKNOWN
                    except sqlite3.Error:
                        count = ROW_COUNT_UNKNOWN
                if self._cancelled:
                    return
                self.signals.counted.emit(self._generation, name, count)
        finally:
            with self._lock:
                self._conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass


class FilteredCountJob(ReadOnlyJob):
    """Counts the rows matching the active filter."""

    def __init__(self, filepath: str, table: str, query: TableQuery) -> None:
        super().__init__(filepath)
        self._table = table
        self._query = query

    def work(self, conn: sqlite3.Connection) -> None:
        sql, params = build_count_sql(self._table, self._query.conditions, self._query.raw_where)
        self.publish(int(conn.execute(sql, params).fetchone()[0]))
