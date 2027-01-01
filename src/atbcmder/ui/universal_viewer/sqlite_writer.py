"""Guarded cell updates for the SQLite viewer.

Browsing always uses read-only connections.  Saving opens a separate short-lived
``mode=rw`` connection, applies every staged cell in one ``BEGIN IMMEDIATE`` transaction,
and closes it.  Each ``UPDATE`` also matches the value *and* storage class the user saw,
so a row changed by another program rolls the whole transaction back instead of being
overwritten.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Optional, Sequence

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.vfs_temp import vfs_temp_root

from .sqlite_query_builder import RowLocator, format_sql_literal, resolve_row_locator
from .sqlite_readonly import load_column_meta, quote_sqlite_identifier, sqlite_file_uri

#: Seconds to wait for another program's write lock.
WRITE_TIMEOUT_S = 2.0


@dataclass(frozen=True, slots=True)
class RowKey:
    """Identity of one row: locator columns and the values they held when it was read."""

    columns: tuple[str, ...]
    values: tuple[Any, ...]
    is_rowid: bool = False

    @classmethod
    def from_locator(cls, locator: RowLocator, values: Sequence[Any]) -> RowKey:
        return cls(locator.columns, tuple(values), locator.is_rowid)


@dataclass(frozen=True, slots=True)
class StagedCellEdit:
    table: str
    row_key: RowKey
    col_name: str
    original_value: Any
    new_value: Any


class SqliteEditError(Exception):
    """A staged edit could not be applied; nothing was written."""


class ConcurrentModificationError(SqliteEditError):
    """The row was changed or removed since it was read."""


class AmbiguousRowError(SqliteEditError):
    """The row key matches more than one row."""


# ---------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------

class EditBlock(Enum):
    """Why a table cannot be edited."""

    COMPACT = "compact"
    TEMP_COPY = "temp_copy"
    SNAPSHOT = "snapshot"
    FILE_READ_ONLY = "file_read_only"
    FOLDER_READ_ONLY = "folder_read_only"
    VIEW = "view"
    NO_LOCATOR = "no_locator"


@dataclass(frozen=True)
class EditEligibility:
    block: Optional[EditBlock] = None

    @property
    def allowed(self) -> bool:
        return self.block is None

    def message(self) -> str:
        """Translated explanation for the Edit toggle's tooltip."""
        if self.block is None:
            return tr("Unlock cell editing for this table")
        return {
            EditBlock.COMPACT: tr("Open the file in the viewer (F3) to edit cells"),
            EditBlock.TEMP_COPY: tr("This is a temporary copy, so changes would be lost"),
            EditBlock.SNAPSHOT: tr("The database is open as a read-only snapshot"),
            EditBlock.FILE_READ_ONLY: tr("You do not have permission to change this file"),
            EditBlock.FOLDER_READ_ONLY: tr("You do not have permission to change this file's folder"),
            EditBlock.VIEW: tr("Views cannot be edited"),
            EditBlock.NO_LOCATOR: tr("Rows in this table cannot be identified safely"),
        }[self.block]


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # different drives, or a relative path
        return False


def check_edit_eligibility(
    db_path: str,
    *,
    compact: bool = False,
    snapshot: bool = False,
    is_view: bool = False,
    locator: Optional[RowLocator] = None,
) -> EditEligibility:
    """Decide whether cells of the current table may be edited."""
    if compact:
        return EditEligibility(EditBlock.COMPACT)
    real = os.path.realpath(db_path)
    if _inside(real, os.path.realpath(vfs_temp_root())):
        return EditEligibility(EditBlock.TEMP_COPY)
    if snapshot:
        return EditEligibility(EditBlock.SNAPSHOT)
    if not os.access(real, os.W_OK):
        return EditEligibility(EditBlock.FILE_READ_ONLY)
    if not os.access(os.path.dirname(real), os.W_OK | os.X_OK):  # SQLite creates its journal there
        return EditEligibility(EditBlock.FOLDER_READ_ONLY)
    if is_view:
        return EditEligibility(EditBlock.VIEW)
    if locator is None:
        return EditEligibility(EditBlock.NO_LOCATOR)
    return EditEligibility()


# ---------------------------------------------------------------------------
# UPDATE building
# ---------------------------------------------------------------------------

def _group_by_row(edits: Iterable[StagedCellEdit]) -> dict[tuple[str, RowKey], list[StagedCellEdit]]:
    groups: dict[tuple[str, RowKey], list[StagedCellEdit]] = {}
    for edit in edits:
        groups.setdefault((edit.table, edit.row_key), []).append(edit)
    return groups


def _key_names(key: RowKey) -> list[str]:
    return list(key.columns) if key.is_rowid else [quote_sqlite_identifier(c) for c in key.columns]


def generate_update_sql(edits: Iterable[StagedCellEdit]) -> str:
    """Readable ``UPDATE`` statements for the preview (not what is executed)."""
    statements: list[str] = []
    for (table, key), cells in _group_by_row(edits).items():
        assignments = ",\n    ".join(
            f"{quote_sqlite_identifier(c.col_name)} = {format_sql_literal(c.new_value)}" for c in cells)
        where = " AND ".join(
            f"{name} IS {format_sql_literal(value)}"
            for name, value in zip(_key_names(key), key.values, strict=True))
        statements.append(
            f"UPDATE {quote_sqlite_identifier(table)}\nSET {assignments}\nWHERE {where};")
    return "\n\n".join(statements)


def _update_row(conn: sqlite3.Connection, table: str, key: RowKey, cells: Sequence[StagedCellEdit]) -> None:
    assignments = ", ".join(f"{quote_sqlite_identifier(c.col_name)} = ?" for c in cells)
    params: list[Any] = [c.new_value for c in cells]
    predicates: list[str] = []
    for name, value in zip(_key_names(key), key.values, strict=True):
        predicates.append(f"({name} IS ? AND typeof({name}) = typeof(?))")
        params += [value, value]
    for cell in cells:
        name = quote_sqlite_identifier(cell.col_name)
        # BINARY: a NOCASE column must still notice a change of case.
        predicates.append(f"({name} IS ? COLLATE BINARY AND typeof({name}) = typeof(?))")
        params += [cell.original_value, cell.original_value]
    cur = conn.execute(
        f"UPDATE {quote_sqlite_identifier(table)} SET {assignments} WHERE {' AND '.join(predicates)}", params)
    try:
        if cur.rowcount == 0:
            raise ConcurrentModificationError(
                safe_tr("A row in \"%s\" was changed by another program. Nothing was saved.", table))
        if cur.rowcount != 1:
            raise AmbiguousRowError(
                safe_tr("More than one row in \"%s\" matches the edited row. Nothing was saved.", table))
    finally:
        cur.close()


def _check_columns(conn: sqlite3.Connection, edits: Sequence[StagedCellEdit]) -> None:
    """Refuse key, generated and unknown columns, and keys that no longer identify rows."""
    for table in {e.table for e in edits}:
        metas = load_column_meta(conn, table)
        locator = resolve_row_locator(conn, table, metas)
        writable = {m.name for m in metas if not m.pk and not m.hidden}
        for edit in edits:
            if edit.table != table:
                continue
            key = edit.row_key
            if locator is None or (key.columns, key.is_rowid) != (locator.columns, locator.is_rowid):
                raise ConcurrentModificationError(
                    safe_tr("The structure of \"%s\" has changed. Nothing was saved.", table))
            if edit.col_name not in writable:
                raise SqliteEditError(safe_tr("Column \"%s\" cannot be edited.", edit.col_name))


def commit_staged_edits(db_path: str, edits: Sequence[StagedCellEdit]) -> int:
    """Apply *edits* in one transaction and return the number of rows changed.

    Raises :class:`SqliteEditError` or ``sqlite3.Error`` after rolling everything back.
    """
    if not edits:
        return 0
    conn = sqlite3.connect(
        sqlite_file_uri(db_path, "rw"), uri=True, timeout=WRITE_TIMEOUT_S, isolation_level=None)
    with closing(conn):
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            _check_columns(conn, edits)
            groups = _group_by_row(edits)
            for (table, key), cells in groups.items():
                _update_row(conn, table, key, cells)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    return len(groups)
