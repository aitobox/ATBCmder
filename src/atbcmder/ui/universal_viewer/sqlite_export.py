"""SQLite table and query result export helpers (CSV, JSON, SQL INSERTs, and Markdown)."""
from __future__ import annotations

import base64
import csv
import math
import sqlite3
from typing import Any, Callable, Iterable, Iterator, Optional, Sequence

from .spreadsheet_helpers import export_file, write_json_array
from .sqlite_query_builder import FilterCondition, RowLocator, SortSpec, build_select_sql, format_sql_literal
from .sqlite_readonly import open_read_only, quote_sqlite_identifier


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode("ascii")
    return str(value)


def _json_cell(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode("ascii")
    return str(value)


def export_to_csv(
    filepath: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> int:
    """Write *headers* and *rows* to *filepath* as UTF-8 CSV. Returns row count."""
    count = 0
    with export_file(filepath) as fh:
        writer = csv.writer(fh)
        if headers:
            writer.writerow(list(headers))
        for row in rows:
            writer.writerow([_csv_cell(v) for v in row])
            count += 1
    return count


def export_to_json(
    filepath: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> int:
    """Write *rows* as a pretty-printed JSON array of objects keyed by *headers*."""
    col_names = list(headers)

    def record(row: Sequence[Any]) -> dict[str, Any]:
        return {
            col_names[idx] if idx < len(col_names) else f"col_{idx}": _json_cell(val)
            for idx, val in enumerate(row)
        }

    with export_file(filepath) as fh:
        count = write_json_array(fh, map(record, rows))
        fh.write("\n")
    return count


def export_to_sql(
    filepath: str,
    table_name: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> int:
    """Write SQLite ``INSERT INTO ... VALUES (...);`` statements to *filepath*."""
    safe_table = quote_sqlite_identifier(table_name or "query_result")
    cols_sql = ", ".join(quote_sqlite_identifier(h) for h in headers)
    prefix = f"INSERT INTO {safe_table} ({cols_sql}) VALUES (" if headers else f"INSERT INTO {safe_table} VALUES ("
    count = 0
    with export_file(filepath) as fh:
        for row in rows:
            vals_sql = ", ".join(format_sql_literal(v) for v in row)
            fh.write(f"{prefix}{vals_sql});\n")
            count += 1
    return count


def _markdown_cell(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"BLOB ({len(value)} B)"
    text = str(value).replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;")
    return "<br>".join(text.splitlines())


def export_to_markdown(
    filepath: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> int:
    """Write a GitHub-flavored Markdown table to *filepath*. Returns row count."""
    count = 0
    with export_file(filepath) as fh:
        fh.write("| " + " | ".join(_markdown_cell(h) for h in headers) + " |\n")
        fh.write("|" + " --- |" * len(headers) + "\n")
        for row in rows:
            fh.write("| " + " | ".join(_markdown_cell(v) for v in row) + " |\n")
            count += 1
    return count


def export_rows(
    fmt: str,
    filepath: str,
    table_name: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> int:
    """Write *rows* in format ``csv``, ``json``, ``sql``, or ``md``. Returns row count."""
    if fmt == "csv":
        return export_to_csv(filepath, headers, rows)
    if fmt == "json":
        return export_to_json(filepath, headers, rows)
    if fmt == "sql":
        return export_to_sql(filepath, table_name, headers, rows)
    if fmt == "md":
        return export_to_markdown(filepath, headers, rows)
    raise ValueError(f"Unsupported export format: {fmt}")


def export_selected_rows(
    fmt: str,
    filepath: str,
    table_name: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    selected: Iterable[int],
) -> int:
    """Export the rows at indexes *selected*, in table order and without duplicates."""
    picked = (rows[i] for i in sorted(set(selected)) if 0 <= i < len(rows))
    return export_rows(fmt, filepath, table_name, headers, picked)


def build_table_select_sql(
    table_name: str,
    columns: Sequence[str] = (),
    *,
    search_text: Optional[str] = None,
    sort_column: Optional[str] = None,
    sort_ascending: bool = True,
    sorts: Sequence[SortSpec] = (),
    conditions: Sequence[FilterCondition] = (),
    raw_where: str = "",
    locator: Optional[RowLocator] = None,
) -> tuple[str, list[Any]]:
    """Parameterized read-only SELECT with quick find over *columns*, filters, and ORDER BY.

    ``sort_column`` is the single-column shorthand for *sorts*.
    """
    if sort_column and not sorts:
        sorts = (SortSpec(sort_column, sort_ascending),)
    return build_select_sql(
        table_name,
        locator=locator,
        conditions=conditions,
        raw_where=raw_where,
        sorts=sorts,
        search_text=search_text,
        search_columns=columns,
    )


def stream_table_rows(
    db_path: str,
    table_name: str,
    *,
    columns: Sequence[str] = (),
    search_text: Optional[str] = None,
    sort_column: Optional[str] = None,
    sort_ascending: bool = True,
    sorts: Sequence[SortSpec] = (),
    conditions: Sequence[FilterCondition] = (),
    raw_where: str = "",
    cancelled: Optional[Callable[[], bool]] = None,
) -> tuple[list[str], Iterator[tuple[Any, ...]]]:
    """Open a read-only connection and stream raw rows for full-table export.

    Once *cancelled* returns True, the running statement ends with an error.
    """
    opened = open_read_only(db_path)
    conn = opened.connection
    if cancelled is not None:
        conn.set_progress_handler(cancelled, 20_000)
    cur = conn.cursor()
    try:
        effective_cols = list(columns)
        if search_text and not effective_cols:
            probe = conn.execute(f"SELECT * FROM {quote_sqlite_identifier(table_name)} LIMIT 0")
            effective_cols = [d[0] for d in probe.description] if probe.description else []
            probe.close()
        sql, params = build_table_select_sql(
            table_name,
            effective_cols,
            search_text=search_text,
            sort_column=sort_column,
            sort_ascending=sort_ascending,
            sorts=sorts,
            conditions=conditions,
            raw_where=raw_where,
        )
        cur.execute(sql, params)
        headers = [d[0] for d in cur.description] if cur.description else []
    except Exception:
        cur.close()
        conn.close()
        raise

    def _iter_rows() -> Iterator[tuple[Any, ...]]:
        try:
            while True:
                batch = cur.fetchmany(1000)
                if not batch:
                    break
                for row in batch:
                    yield row
        finally:
            try:
                cur.close()
            except sqlite3.Error:
                pass
            try:
                conn.close()
            except sqlite3.Error:
                pass

    return headers, _iter_rows()
