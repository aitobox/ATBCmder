"""SQLite table and query result export helpers (CSV, JSON, and SQL INSERTs)."""
from __future__ import annotations

import base64
import csv
import json
import math
import sqlite3
from typing import Any, Iterable, Iterator, Optional, Sequence

from .sqlite_readonly import escape_like_pattern, open_read_only, quote_sqlite_identifier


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


def format_sql_literal(value: Any) -> str:
    """Format a Python/SQLite cell value as a valid SQLite SQL literal."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return "NULL"
        return repr(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"X'{bytes(value).hex().upper()}'"
    text = str(value).replace("'", "''")
    return f"'{text}'"


def export_to_csv(
    filepath: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> int:
    """Write *headers* and *rows* to *filepath* as UTF-8 CSV. Returns row count."""
    count = 0
    with open(filepath, "w", encoding="utf-8", newline="") as fh:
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
    records: list[dict[str, Any]] = []
    for row in rows:
        record: dict[str, Any] = {}
        for idx, val in enumerate(row):
            key = col_names[idx] if idx < len(col_names) else f"col_{idx}"
            record[key] = _json_cell(val)
        records.append(record)
    with open(filepath, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return len(records)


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
    with open(filepath, "w", encoding="utf-8") as fh:
        for row in rows:
            vals_sql = ", ".join(format_sql_literal(v) for v in row)
            fh.write(f"{prefix}{vals_sql});\n")
            count += 1
    return count


def build_table_select_sql(
    table_name: str,
    columns: Sequence[str] = (),
    *,
    search_text: Optional[str] = None,
    sort_column: Optional[str] = None,
    sort_ascending: bool = True,
) -> tuple[str, list[Any]]:
    """Build a parameterized read-only SELECT for *table_name* with optional LIKE & ORDER BY."""
    quoted_table = quote_sqlite_identifier(table_name)
    sql = f"SELECT * FROM {quoted_table}"
    params: list[Any] = []
    if search_text and columns:
        pattern = escape_like_pattern(search_text)
        clauses = [f"CAST({quote_sqlite_identifier(c)} AS TEXT) LIKE ? ESCAPE '\\'" for c in columns]
        sql += " WHERE " + " OR ".join(clauses)
        params.extend([pattern] * len(columns))
    if sort_column:
        direction = "ASC" if sort_ascending else "DESC"
        sql += f" ORDER BY {quote_sqlite_identifier(sort_column)} {direction}"
    return sql, params


def stream_table_rows(
    db_path: str,
    table_name: str,
    *,
    columns: Sequence[str] = (),
    search_text: Optional[str] = None,
    sort_column: Optional[str] = None,
    sort_ascending: bool = True,
) -> tuple[list[str], Iterator[tuple[Any, ...]]]:
    """Open a read-only connection and stream raw rows for full-table export."""
    opened = open_read_only(db_path)
    conn = opened.connection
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
