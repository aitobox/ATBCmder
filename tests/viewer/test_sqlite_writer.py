"""SQLite viewer cell writer (#488): optimistic concurrency, rollback, and eligibility."""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atbcmder.core import vfs_temp
from atbcmder.ui.universal_viewer import sqlite_writer
from atbcmder.ui.universal_viewer.sqlite_query_builder import RowLocator
from atbcmder.ui.universal_viewer.sqlite_writer import (
    AmbiguousRowError,
    ConcurrentModificationError,
    EditBlock,
    RowKey,
    SqliteEditError,
    StagedCellEdit,
    check_edit_eligibility,
    commit_staged_edits,
    generate_update_sql,
)


def run(path: Path, *statements: str) -> None:
    with closing(sqlite3.connect(path)) as conn:
        for statement in statements:
            conn.execute(statement)
        conn.commit()


def rows(path: Path, sql: str) -> list[tuple]:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(sql).fetchall()


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "w #1?.db"  # characters that need escaping in a file: URI
    run(
        path,
        "CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT, v, data BLOB)",
        "INSERT INTO t VALUES (1, 'one', 1, x'00'), (2, NULL, 1.0, NULL), (3, '', 'x', x'01')",
    )
    return path


def key(value: object) -> RowKey:
    return RowKey(("id",), (value,))


def edit(row: int, col: str, old: object, new: object) -> StagedCellEdit:
    return StagedCellEdit("t", key(row), col, old, new)


def test_updates_several_cells_and_rows(db):
    assert commit_staged_edits(str(db), [
        edit(1, "name", "one", None),
        edit(1, "data", b"\x00", b"\xff" * 1000),
        edit(2, "name", None, "NULL"),
    ]) == 2
    assert rows(db, "SELECT name, data FROM t ORDER BY id") == [
        (None, b"\xff" * 1000), ("NULL", None), ("", b"\x01")]
    assert commit_staged_edits(str(db), []) == 0


@pytest.mark.parametrize("row, col, wrong", [
    (2, "name", ""),      # NULL is not ""
    (3, "name", None),
    (1, "v", 1.0),        # INTEGER 1 is not REAL 1.0
    (2, "v", 1),
    (1, "data", "\x00"),  # BLOB is not TEXT
])
def test_storage_class_drift_is_a_conflict(db, row, col, wrong):
    with pytest.raises(ConcurrentModificationError):
        commit_staged_edits(str(db), [edit(row, col, wrong, "new")])


def test_case_change_in_a_nocase_column_is_a_conflict(db):
    run(db, "CREATE TABLE n (id INTEGER PRIMARY KEY, c TEXT COLLATE NOCASE)", "INSERT INTO n VALUES (1, 'ABC')")
    with pytest.raises(ConcurrentModificationError):
        commit_staged_edits(str(db), [StagedCellEdit("n", key(1), "c", "abc", "x")])


@pytest.mark.parametrize("change", [
    "UPDATE t SET name = 'external' WHERE id = 3",
    "DELETE FROM t WHERE id = 3",
])
def test_external_change_rolls_back_every_row(db, change):
    edits = [edit(1, "name", "one", "mine"), edit(3, "name", "", "mine")]
    run(db, change)
    with pytest.raises(ConcurrentModificationError):
        commit_staged_edits(str(db), edits)
    assert rows(db, "SELECT name FROM t WHERE id = 1") == [("one",)]


@pytest.mark.parametrize("suffix", ["", " DEFERRABLE INITIALLY DEFERRED"])
def test_foreign_key_violation_rolls_back(db, suffix):
    run(
        db,
        f"CREATE TABLE child (id INTEGER PRIMARY KEY, t_id INTEGER REFERENCES t(id){suffix}, note TEXT)",
        "INSERT INTO child VALUES (1, 1, 'a'), (2, 1, 'b')",
    )
    with pytest.raises(sqlite3.IntegrityError):
        commit_staged_edits(str(db), [
            StagedCellEdit("child", key(1), "note", "a", "changed"),
            StagedCellEdit("child", key(2), "t_id", 1, 999),
        ])
    assert rows(db, "SELECT t_id, note FROM child") == [(1, "a"), (1, "b")]


def test_composite_key_without_rowid(db):
    run(
        db,
        "CREATE TABLE c (a TEXT, b INTEGER, v TEXT, PRIMARY KEY (a, b)) WITHOUT ROWID",
        "INSERT INTO c VALUES ('x', 1, 'p'), ('x', 2, 'q')",
    )
    commit_staged_edits(str(db), [StagedCellEdit("c", RowKey(("a", "b"), ("x", 2)), "v", "q", "new")])
    assert rows(db, "SELECT v FROM c ORDER BY b") == [("p",), ("new",)]


def test_rowid_table(db):
    run(db, "CREATE TABLE r (v)", "INSERT INTO r VALUES ('same'), ('same')")
    commit_staged_edits(str(db), [
        StagedCellEdit("r", RowKey(("_rowid_",), (2,), is_rowid=True), "v", "same", "second")])
    assert rows(db, "SELECT v FROM r ORDER BY rowid") == [("same",), ("second",)]


def test_duplicate_null_keys_are_ambiguous(db):
    # A non-INTEGER primary key accepts several NULLs.
    run(db, "CREATE TABLE d (k TEXT PRIMARY KEY, v)", "INSERT INTO d VALUES (NULL, 1), (NULL, 1)")
    with pytest.raises(AmbiguousRowError):
        commit_staged_edits(str(db), [StagedCellEdit("d", RowKey(("k",), (None,)), "v", 1, 2)])
    assert rows(db, "SELECT v FROM d") == [(1,), (1,)]


def test_key_generated_and_unknown_columns_are_refused(db):
    run(db, "CREATE TABLE g (id INTEGER PRIMARY KEY, a, b AS (a + 1))", "INSERT INTO g (a) VALUES (1)")
    for col, old in (("id", 1), ("b", 2), ("nope", 1)):
        with pytest.raises(SqliteEditError):
            commit_staged_edits(str(db), [StagedCellEdit("g", key(1), col, old, 5)])
    with pytest.raises(ConcurrentModificationError):  # the key no longer matches the schema
        commit_staged_edits(str(db), [
            StagedCellEdit("g", RowKey(("_rowid_",), (1,), is_rowid=True), "a", 1, 5)])


def test_locked_database_fails_and_writes_nothing(db, monkeypatch):
    monkeypatch.setattr(sqlite_writer, "WRITE_TIMEOUT_S", 0.05)
    with closing(sqlite3.connect(db, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            commit_staged_edits(str(db), [edit(1, "name", "one", "x")])
        other.execute("ROLLBACK")
    commit_staged_edits(str(db), [edit(1, "name", "one", "x")])


def test_missing_database_is_not_created(tmp_path):
    missing = tmp_path / "gone.db"
    with pytest.raises(sqlite3.OperationalError):
        commit_staged_edits(str(missing), [edit(1, "name", "one", "x")])
    assert not missing.exists()


def test_preview_sql_is_valid_and_matches_the_commit(db):
    edits = [edit(1, "name", "one", "it's"), edit(1, "v", 1, None), edit(3, "data", b"\x01", b"\xab")]
    sql = generate_update_sql(edits)
    assert sql.count("UPDATE") == 2 and "X'AB'" in sql and "'it''s'" in sql
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript(sql)
        assert conn.execute("SELECT name, v FROM t WHERE id = 1").fetchone() == ("it's", None)


# ---------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------

LOCATOR = RowLocator(("id",))


def test_eligible_file(db):
    result = check_edit_eligibility(str(db), locator=LOCATOR)
    assert result.allowed and result.message()


@pytest.mark.parametrize("kwargs, block", [
    ({"compact": True, "locator": LOCATOR}, EditBlock.COMPACT),
    ({"snapshot": True, "locator": LOCATOR}, EditBlock.SNAPSHOT),
    ({"is_view": True}, EditBlock.VIEW),
    ({}, EditBlock.NO_LOCATOR),
])
def test_blocked_states(db, kwargs, block):
    result = check_edit_eligibility(str(db), **kwargs)
    assert result.block is block and not result.allowed and result.message()


def test_vfs_temp_copies_are_blocked_even_through_a_symlink(tmp_path, db, monkeypatch):
    root = tmp_path / "vfs-root"
    root.mkdir()
    monkeypatch.setattr(sqlite_writer, "vfs_temp_root", lambda: root)
    copy = root / "pid" / "copy.db"
    copy.parent.mkdir()
    copy.write_bytes(db.read_bytes())
    link = tmp_path / "link.db"
    link.symlink_to(copy)
    for path in (copy, link):
        assert check_edit_eligibility(str(path), locator=LOCATOR).block is EditBlock.TEMP_COPY
    assert vfs_temp.vfs_temp_root().name  # the real root stays resolvable


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root ignores permissions")
def test_read_only_file_and_folder_are_blocked(db):
    db.chmod(0o444)
    assert check_edit_eligibility(str(db), locator=LOCATOR).block is EditBlock.FILE_READ_ONLY
    db.chmod(0o644)
    db.parent.chmod(0o555)
    try:
        assert check_edit_eligibility(str(db), locator=LOCATOR).block is EditBlock.FOLDER_READ_ONLY
    finally:
        db.parent.chmod(0o755)
