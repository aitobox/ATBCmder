"""Read-only SQLite connections for the viewer.

``open_read_only`` opens with ``mode=ro``, a short busy timeout, ``PRAGMA
query_only`` and an authorizer that refuses anything but reads, so neither a
query nor a crafted view can modify the file.  A WAL database in a folder the
user cannot write to cannot be opened ``mode=ro`` (SQLite must create the
``-shm`` file); that case falls back to ``immutable=1``, which reads the main
database file as a snapshot without WAL contents.
"""
from __future__ import annotations

import os
import sqlite3
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional

#: Seconds to wait for a writer's lock before giving up (keeps the GUI responsive).
BUSY_TIMEOUT_S = 0.5

_ALLOWED_ACTIONS = frozenset({
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
})
#: Schema introspection PRAGMAs that are strictly read-only and accept a table/index name in ``arg2``.
_READ_INTROSPECT_PRAGMAS = frozenset({
    "table_info", "table_xinfo", "index_list", "index_info", "index_xinfo",
    "foreign_key_list",
})
#: PRAGMAs that read state only when invoked without a value argument (``arg2 is None``).
_READ_NOARG_PRAGMAS = frozenset({
    "database_list", "collation_list", "function_list", "compile_options",
    "page_count", "page_size", "encoding", "user_version", "application_id",
    "schema_version", "freelist_count", "journal_mode", "integrity_check",
})
#: Union kept for backwards compatibility.
_READ_PRAGMAS = _READ_INTROSPECT_PRAGMAS | _READ_NOARG_PRAGMAS


def quote_sqlite_identifier(name: str) -> str:
    """Safely double-quote a SQLite table or column identifier."""
    if "\x00" in name:
        raise ValueError("SQLite identifier cannot contain NUL bytes")
    return '"' + name.replace('"', '""') + '"'


def escape_like_pattern(query: str, escape_char: str = "\\") -> str:
    """Escape LIKE wildcards (``%``, ``_``, and *escape_char*) for substring search."""
    escaped = query.replace(escape_char, escape_char + escape_char)
    escaped = escaped.replace("%", escape_char + "%")
    escaped = escaped.replace("_", escape_char + "_")
    return f"%{escaped}%"


def _authorizer(action: int, arg1: str | None, arg2: str | None,
                _db: str | None, _trigger: str | None) -> int:
    """Strict allowlist authorizer permitting only read-only SQLite operations.

    Explicitly denies INSERT, UPDATE, DELETE, CREATE_*, DROP_*, ALTER_*,
    ATTACH, DETACH, REINDEX, VACUUM, SAVEPOINT, TRANSACTION, and mutating
    PRAGMA statements (any PRAGMA outside the read-only allowlist or passing
    a value to a state-reading PRAGMA).
    """
    if action in _ALLOWED_ACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and arg1:
        pragma = arg1.lower()
        if pragma in _READ_INTROSPECT_PRAGMAS:
            return sqlite3.SQLITE_OK
        if pragma in _READ_NOARG_PRAGMAS and arg2 is None:
            return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@dataclass(frozen=True)
class ReadOnlyOpen:
    connection: sqlite3.Connection
    #: True when the immutable snapshot fallback was used.
    snapshot: bool


def sqlite_file_uri(filepath: str, mode: str) -> str:
    """``file:`` URI opening *filepath* with the given SQLite *mode* (``ro`` or ``rw``)."""
    return f"file:{urllib.request.pathname2url(os.path.abspath(filepath))}?mode={mode}"


def _connect(filepath: str, *, immutable: bool) -> sqlite3.Connection:
    uri = sqlite_file_uri(filepath, "ro")
    if immutable:
        uri += "&immutable=1"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False, timeout=BUSY_TIMEOUT_S)
    try:
        conn.execute("PRAGMA query_only = ON")
        conn.set_authorizer(_authorizer)
        # Touch the schema now so open-time failures surface here.
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def open_read_only(filepath: str) -> ReadOnlyOpen:
    """Open *filepath* read-only, falling back to an immutable snapshot."""
    try:
        return ReadOnlyOpen(_connect(filepath, immutable=False), snapshot=False)
    except sqlite3.OperationalError as first:
        # WAL in a read-only folder: "unable to open database file" or
        # "attempt to write a readonly database". Other errors are real.
        message = str(first).lower()
        if "unable to open" not in message and "readonly" not in message and "read-only" not in message:
            raise
        return ReadOnlyOpen(_connect(filepath, immutable=True), snapshot=True)


# ---------------------------------------------------------------------------
# Metadata introspection
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DatabaseInfo:
    """Database-level facts for the overview page; ``None`` marks an unreadable value."""

    file_size: Optional[int] = None
    sqlite_version: str = sqlite3.sqlite_version
    page_count: Optional[int] = None
    page_size: Optional[int] = None
    encoding: Optional[str] = None
    journal_mode: Optional[str] = None
    freelist_count: Optional[int] = None
    user_version: Optional[int] = None
    application_id: Optional[int] = None

    @property
    def freelist_bytes(self) -> Optional[int]:
        if self.freelist_count is None or self.page_size is None:
            return None
        return self.freelist_count * self.page_size


def load_database_info(conn: sqlite3.Connection, filepath: str) -> DatabaseInfo:
    """Read database-level metadata through read-only PRAGMAs."""

    def pragma(name: str) -> Any:
        try:
            row = conn.execute(f"PRAGMA {name}").fetchone()
        except sqlite3.Error:
            return None
        return row[0] if row else None

    try:
        file_size: Optional[int] = os.path.getsize(filepath)
    except OSError:
        file_size = None
    return DatabaseInfo(
        file_size=file_size,
        page_count=pragma("page_count"),
        page_size=pragma("page_size"),
        encoding=pragma("encoding"),
        journal_mode=pragma("journal_mode"),
        freelist_count=pragma("freelist_count"),
        user_version=pragma("user_version"),
        application_id=pragma("application_id"),
    )


@dataclass(frozen=True)
class ColumnMeta:
    """One ``PRAGMA table_xinfo`` row."""

    name: str
    col_type: str = ""
    not_null: bool = False
    default_value: Optional[str] = None
    #: 1-based position in the primary key, 0 when not part of it.
    pk: int = 0
    #: 0 normal, 1 hidden (virtual table), 2 virtual generated, 3 stored generated.
    hidden: int = 0

    @property
    def is_generated(self) -> bool:
        return self.hidden in (2, 3)


def load_column_meta(conn: sqlite3.Connection, table_name: str) -> list[ColumnMeta]:
    """Column metadata of *table_name*, including hidden and generated columns."""
    rows = conn.execute(f"PRAGMA table_xinfo({quote_sqlite_identifier(table_name)})").fetchall()
    return [
        ColumnMeta(
            name=str(row[1]),
            col_type=str(row[2] or ""),
            not_null=bool(row[3]),
            default_value=None if row[4] is None else str(row[4]),
            pk=int(row[5]),
            hidden=int(row[6]),
        )
        for row in rows
    ]
