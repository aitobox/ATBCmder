"""Parameterized SELECT building for the SQLite viewer: filters, sorting, and row locators.

Everything here is plain Python over the stdlib ``sqlite3`` module.  Values always travel
as bound parameters; only :func:`conditions_to_where_sql` renders literals, for showing a
visual filter as editable SQL text.
"""
from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Optional, Sequence

from .sqlite_format import format_sql, tokenize_sql
from .sqlite_readonly import ColumnMeta, escape_like_pattern, load_column_meta, quote_sqlite_identifier

__all__ = [
    "FilterCondition", "FilterOp", "RowLocator", "SortSpec", "build_count_sql", "build_order_by",
    "build_search_clause", "build_select_sql", "build_where", "check_where_expression",
    "coerce_filter_value", "column_affinity", "conditions_to_where_sql", "format_sql",
    "format_sql_literal", "parse_number", "resolve_row_locator", "validate_where",
]

_INT_RE = re.compile(r"[+-]?\d+\Z", re.ASCII)
_FLOAT_RE = re.compile(r"[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?\Z", re.ASCII)
_INT64_MIN, _INT64_MAX = -(2 ** 63), 2 ** 63 - 1

#: Names addressing the implicit rowid, in lookup order.
_ROWID_ALIASES = ("_rowid_", "rowid", "oid")
#: Suffixes of the shadow tables that FTS and R*Tree virtual tables manage themselves.
_SHADOW_SUFFIXES = frozenset({
    "content", "data", "idx", "docsize", "config", "segments", "segdir", "stat",
    "node", "parent", "rowid",
})
#: OR operands per parenthesized group; SQLite caps expression depth at 1000.
_OR_GROUP = 200


class FilterOp(Enum):
    """Operators offered by the visual filter; values are stable identifiers."""

    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GE = "ge"
    LT = "lt"
    LE = "le"
    CONTAINS = "contains"
    NOT_CONTAINS = "not_contains"
    STARTS_WITH = "starts_with"
    ENDS_WITH = "ends_with"
    IS_NULL = "is_null"
    IS_NOT_NULL = "is_not_null"

    @property
    def needs_value(self) -> bool:
        return self not in (FilterOp.IS_NULL, FilterOp.IS_NOT_NULL)


@dataclass(frozen=True)
class FilterCondition:
    column: str
    op: FilterOp
    value: Any = None


@dataclass(frozen=True)
class SortSpec:
    column: str
    ascending: bool = True


@dataclass(frozen=True)
class RowLocator:
    """Columns that identify one row: the explicit primary key or a rowid alias."""

    columns: tuple[str, ...]
    is_rowid: bool = False

    def select_expressions(self) -> list[str]:
        # A rowid alias stays unquoted: SQLite reads an unresolved "name" as a string literal.
        return list(self.columns) if self.is_rowid else [quote_sqlite_identifier(c) for c in self.columns]


def resolve_row_locator(
    conn: sqlite3.Connection,
    table_name: str,
    columns: Optional[Sequence[ColumnMeta]] = None,
) -> Optional[RowLocator]:
    """Explicit primary key, else the first unshadowed rowid alias, else ``None``.

    Views, virtual tables and the shadow tables behind them have no locator: their rows
    must not be edited one cell at a time.
    """
    row = conn.execute(
        "SELECT type, sql FROM sqlite_master WHERE name = ? COLLATE NOCASE AND type IN ('table', 'view')",
        (table_name,),
    ).fetchone()
    if row is None or row[0] != "table" or _is_virtual(row[1]) or _is_shadow_table(conn, table_name):
        return None
    metas = load_column_meta(conn, table_name) if columns is None else list(columns)
    key = sorted((m for m in metas if m.pk), key=lambda m: m.pk)
    if key:
        return RowLocator(tuple(m.name for m in key))
    taken = {m.name.lower() for m in metas}
    for alias in _ROWID_ALIASES:
        if alias not in taken:
            return RowLocator((alias,), is_rowid=True)
    return None


def _is_virtual(sql: Optional[str]) -> bool:
    return bool(re.match(r"\s*CREATE\s+VIRTUAL\s+TABLE", sql or "", re.IGNORECASE))


def _is_shadow_table(conn: sqlite3.Connection, table_name: str) -> bool:
    base, sep, suffix = table_name.rpartition("_")
    if not sep or suffix.lower() not in _SHADOW_SUFFIXES:
        return False
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ? COLLATE NOCASE", (base,)
    ).fetchone()
    return row is not None and _is_virtual(row[0])


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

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


def column_affinity(col_type: str) -> str:
    """SQLite's affinity rules for a declared type (``TEXT``, ``INTEGER``, ``REAL``, ``BLOB``, ``NUMERIC``)."""
    declared = col_type.upper()
    if "INT" in declared:
        return "INTEGER"
    if any(tag in declared for tag in ("CHAR", "CLOB", "TEXT")):
        return "TEXT"
    if not declared or "BLOB" in declared:
        return "BLOB"
    if any(tag in declared for tag in ("REAL", "FLOA", "DOUB")):
        return "REAL"
    return "NUMERIC"


def parse_number(text: str) -> Optional[int | float]:
    """Parse a plain decimal number; integers beyond 64 bits become floats as in SQLite."""
    stripped = text.strip()
    if _INT_RE.match(stripped):
        number = int(stripped) if len(stripped) <= 20 else None
        if number is not None and _INT64_MIN <= number <= _INT64_MAX:
            return number
    if _FLOAT_RE.match(stripped):
        value = float(stripped)
        return value if value not in (float("inf"), float("-inf")) else None
    return None


def coerce_filter_value(text: str, col_type: str) -> Any:
    """Typed comparison value for filter *text*, so ``5`` also matches numbers in untyped columns."""
    if column_affinity(col_type) == "TEXT":
        return text
    number = parse_number(text)
    return text if number is None else number


# ---------------------------------------------------------------------------
# WHERE / ORDER BY / SELECT
# ---------------------------------------------------------------------------

_COMPARISONS = {FilterOp.GT: ">", FilterOp.GE: ">=", FilterOp.LT: "<", FilterOp.LE: "<="}


def _condition_sql(cond: FilterCondition) -> tuple[str, list[Any]]:
    col = quote_sqlite_identifier(cond.column)
    op, value = cond.op, cond.value
    if op is FilterOp.IS_NULL or (op is FilterOp.EQ and value is None):
        return f"{col} IS NULL", []
    if op is FilterOp.IS_NOT_NULL or (op is FilterOp.NE and value is None):
        return f"{col} IS NOT NULL", []
    if op is FilterOp.EQ:
        return f"{col} = ?", [value]
    if op is FilterOp.NE:
        return f"{col} IS NOT ?", [value]  # unlike <>, keeps NULL rows
    if op in _COMPARISONS:
        return f"{col} {_COMPARISONS[op]} ?", [value]
    contains = escape_like_pattern(str(value))
    text = f"CAST({col} AS TEXT)"
    if op is FilterOp.CONTAINS:
        return f"{text} LIKE ? ESCAPE '\\'", [contains]
    if op is FilterOp.NOT_CONTAINS:
        return f"({col} IS NULL OR {text} NOT LIKE ? ESCAPE '\\')", [contains]
    if op is FilterOp.STARTS_WITH:
        return f"{text} LIKE ? ESCAPE '\\'", [contains[1:]]
    return f"{text} LIKE ? ESCAPE '\\'", [contains[:-1]]


def conditions_to_where_sql(conditions: Iterable[FilterCondition]) -> str:
    """Render conditions as a standalone SQL expression with literal values."""
    parts: list[str] = []
    for cond in conditions:
        sql, params = _condition_sql(cond)
        parts.append(_bind_literal(sql, params[0]) if params else sql)
    return " AND ".join(parts)


def _bind_literal(sql: str, value: Any) -> str:
    """Replace the ``?`` parameter token; a quoted column name may itself contain ``?``."""
    return "".join(
        token.leading + (format_sql_literal(value) if token.text == "?" else token.text)
        for token in tokenize_sql(sql)
    )


def check_where_expression(expression: str) -> Optional[str]:
    """Reason *expression* cannot be a single WHERE expression, or ``None``.

    Closing more parentheses than it opens would escape the ``WHERE (...)`` wrapper.
    """
    depth = 0
    for token in tokenize_sql(expression):
        if token.text == "(":
            depth += 1
        elif token.text == ")":
            depth -= 1
            if depth < 0:
                return "unbalanced parentheses"
        elif token.text == ";":
            return 'unexpected ";"'
        elif token.unterminated:
            return "unterminated string or comment"
    return "unbalanced parentheses" if depth else None


def validate_where(conn: sqlite3.Connection, table_name: str, expression: str) -> Optional[str]:
    """Compile *expression* against *table_name* without running it; return the error or ``None``."""
    problem = check_where_expression(expression)
    if problem is not None:
        return problem
    try:
        conn.execute(
            f"EXPLAIN SELECT 1 FROM {quote_sqlite_identifier(table_name)} WHERE ({expression}\n)"
        ).close()
    except (sqlite3.Error, sqlite3.Warning, ValueError) as exc:
        return str(exc)
    return None


def build_search_clause(columns: Sequence[str], text: str) -> tuple[str, list[Any]]:
    """``(col LIKE ? OR ...)`` over every column, grouped to stay within SQLite's depth limit."""
    pattern = escape_like_pattern(text)
    clauses = [f"CAST({quote_sqlite_identifier(c)} AS TEXT) LIKE ? ESCAPE '\\'" for c in columns]
    groups = [
        "(" + " OR ".join(clauses[i:i + _OR_GROUP]) + ")" for i in range(0, len(clauses), _OR_GROUP)
    ]
    return "(" + " OR ".join(groups) + ")", [pattern] * len(clauses)


def build_where(
    conditions: Sequence[FilterCondition] = (),
    raw_where: str = "",
    *,
    search_text: Optional[str] = None,
    search_columns: Sequence[str] = (),
) -> tuple[str, list[Any]]:
    """``" WHERE ..."`` (or ``""``) combining visual conditions, a raw clause, and quick find."""
    parts: list[str] = []
    params: list[Any] = []
    for cond in conditions:
        sql, values = _condition_sql(cond)
        parts.append(sql)
        params.extend(values)
    if raw_where.strip():
        problem = check_where_expression(raw_where)
        if problem is not None:
            raise ValueError(problem)
        parts.append(f"({raw_where.strip()}\n)")  # newline ends a trailing "--" comment
    if search_text and search_columns:
        sql, values = build_search_clause(search_columns, search_text)
        parts.append(sql)
        params.extend(values)
    return (" WHERE " + " AND ".join(parts) if parts else ""), params


def build_order_by(sorts: Sequence[SortSpec]) -> str:
    if not sorts:
        return ""
    return " ORDER BY " + ", ".join(
        f"{quote_sqlite_identifier(s.column)} {'ASC' if s.ascending else 'DESC'}" for s in sorts
    )


def build_select_sql(
    table_name: str,
    *,
    locator: Optional[RowLocator] = None,
    conditions: Sequence[FilterCondition] = (),
    raw_where: str = "",
    sorts: Sequence[SortSpec] = (),
    search_text: Optional[str] = None,
    search_columns: Sequence[str] = (),
) -> tuple[str, list[Any]]:
    """Parameterized SELECT; locator columns, when given, come before the table's own columns."""
    where, params = build_where(
        conditions, raw_where, search_text=search_text, search_columns=search_columns)
    selected = ", ".join([*(locator.select_expressions() if locator else ()), "*"])
    sql = f"SELECT {selected} FROM {quote_sqlite_identifier(table_name)}{where}{build_order_by(sorts)}"
    return sql, params


def build_count_sql(
    table_name: str,
    conditions: Sequence[FilterCondition] = (),
    raw_where: str = "",
) -> tuple[str, list[Any]]:
    where, params = build_where(conditions, raw_where)
    return f"SELECT count(*) FROM {quote_sqlite_identifier(table_name)}{where}", params
