"""SQLite database overview, integrity check, and global search (#491)."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest
from PySide6.QtCore import QThreadPool

from atbcmder.ui.universal_viewer import sqlite_global_search as search_module
from atbcmder.ui.universal_viewer.sqlite_global_search import (
    GlobalDbSearchRunnable,
    GlobalDbSearchWidget,
    SearchOptions,
    TableMatches,
)
from atbcmder.ui.universal_viewer.sqlite_overview import DatabaseOverviewWidget, IntegrityCheckRunnable
from atbcmder.ui.universal_viewer.sqlite_readonly import load_database_info, open_read_only
from atbcmder.ui.universal_viewer.sqlite_writer import RowKey


@pytest.fixture
def db(tmp_path: Path) -> str:
    path = str(tmp_path / "g.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT, note, pic BLOB)")
    conn.executemany("INSERT INTO people VALUES (?, ?, ?, ?)", [
        (1, "Émile 50%", 42, b"needle"), (2, "émile", "42nd", None), (3, "Needle", None, None)])
    conn.execute("CREATE TABLE logs (msg TEXT)")
    conn.executemany("INSERT INTO logs VALUES (?)", [(f"needle {i}",) for i in range(300)])
    conn.execute("CREATE TABLE pairs (a, b, v, PRIMARY KEY (a, b)) WITHOUT ROWID")
    conn.execute("INSERT INTO pairs VALUES ('x', 1, 'needle')")
    conn.execute("CREATE VIEW v_people AS SELECT name FROM people")
    conn.commit()
    conn.close()
    return path


TABLES = ["people", "logs", "pairs"]


def scan(db: str, query: str, tables=TABLES, options=SearchOptions(), **kwargs) -> dict[str, TableMatches]:  # noqa: B008
    job = GlobalDbSearchRunnable(db, tables, query, options, **kwargs)
    found: list[TableMatches] = []
    job.signals.result.connect(lambda _generation, result: found.append(result))
    job.run()
    return {f.table: f for f in found}


def hits(found: TableMatches) -> list[tuple]:
    return [(m.row_key.values if m.row_key else None, m.column, m.value) for m in found.matches]


def test_search_covers_types_and_skips_blobs(db):
    found = scan(db, "42")
    assert hits(found["people"]) == [((1,), "note", 42), ((2,), "note", "42nd")]
    found = scan(db, "needle")
    assert hits(found["people"]) == [((3,), "name", "Needle")]  # not the BLOB
    assert found["pairs"].matches[0].row_key == RowKey(("a", "b"), ("x", 1))
    assert found["logs"].matches[0].row_key == RowKey(("_rowid_",), (1,), is_rowid=True)


def test_search_options(db):
    assert hits(scan(db, "%")["people"]) == [((1,), "name", "Émile 50%")]
    assert len(scan(db, "émile")["people"].matches) == 2  # case folding beyond ASCII
    assert len(scan(db, "émile", options=SearchOptions(case_sensitive=True))["people"].matches) == 1
    assert hits(scan(db, "42", options=SearchOptions(exact=True))["people"]) == [((1,), "note", 42)]
    assert hits(scan(db, r"^\d+nd$", options=SearchOptions(regex=True))["people"]) == [((2,), "note", "42nd")]
    with pytest.raises(re.error):
        GlobalDbSearchRunnable(db, TABLES, "(", SearchOptions(regex=True))


def test_search_caps(db):
    found = scan(db, "needle")
    assert len(found["logs"].matches) == 200 and found["logs"].truncated
    found = scan(db, "needle", per_table=200, total=101)
    assert sum(len(f.matches) for f in found.values()) == 101
    assert found["logs"].truncated and found["pairs"].truncated


def test_view_rows_have_no_key_and_bad_tables_do_not_stop_the_search(db):
    found = scan(db, "needle", tables=["missing", "v_people", "pairs"])
    assert hits(found["v_people"]) == [(None, "name", "Needle")]
    assert found["pairs"].matches
    conn = sqlite3.connect(db)
    conn.execute("CREATE VIEW broken AS SELECT * FROM nowhere")
    conn.commit()
    conn.close()
    found = scan(db, "needle", tables=["broken", "pairs"])
    assert found["broken"].error and found["pairs"].matches


def test_very_wide_table(tmp_path):
    path = str(tmp_path / "wide.db")
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE wide ({', '.join(f'c{i}' for i in range(1500))})")
    conn.execute("INSERT INTO wide (c1499) VALUES ('needle')")
    conn.commit()
    conn.close()
    assert hits(scan(path, "needle", tables=["wide"])["wide"]) == [((1,), "c1499", "needle")]


def test_search_widget_groups_results_and_activates(db, qtbot):
    widget = GlobalDbSearchWidget()
    qtbot.addWidget(widget)
    widget.set_database(db, [("table", t) for t in TABLES] + [("view", "v_people")])
    assert not widget.views_check.isChecked() and widget.scope_combo.count() == 4
    widget.query_edit.setText("needle")
    widget.start_search()
    qtbot.waitUntil(lambda: not widget.is_searching, timeout=5000)
    assert [widget.tree.topLevelItem(i).text(0) for i in range(3)] == ["people (1)", "logs (200+)", "pairs (1)"]
    assert widget.match_count == 202 and widget.is_truncated and "202+" in widget.status_label.text()
    with qtbot.waitSignal(widget.result_activated) as got:
        widget.tree.itemActivated.emit(widget.tree.topLevelItem(0).child(0), 0)
    assert got.args == ["people", RowKey(("id",), (3,)), "name", "Needle"]

    widget.views_check.setChecked(True)
    widget.scope_combo.setCurrentIndex(widget.scope_combo.findData("v_people"))
    widget.start_search()
    qtbot.waitUntil(lambda: not widget.is_searching, timeout=5000)
    assert widget.tree.topLevelItemCount() == 1 and widget.match_count == 1

    widget.regex_check.setChecked(True)
    widget.query_edit.setText("(")
    widget.start_search()
    assert not widget.is_searching and widget._state == "failed"


def test_search_can_be_cancelled(db, qtbot, monkeypatch):
    widget = GlobalDbSearchWidget()
    qtbot.addWidget(widget)
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE VIEW endless AS WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT x FROM c")
    conn.commit()
    conn.close()
    widget.set_database(db, [("view", "endless")])
    widget.views_check.setChecked(True)
    monkeypatch.setattr(search_module, "MAX_MATCHES_PER_TABLE", 200)
    widget.query_edit.setText("no such value")
    widget.start_search()
    assert widget.is_searching
    widget.cancel_search()
    assert not widget.is_searching and widget.match_count == 0
    assert QThreadPool.globalInstance().waitForDone(5000)


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

@pytest.fixture
def overview(db, qtbot):
    widget = DatabaseOverviewWidget()
    qtbot.addWidget(widget)
    conn = open_read_only(db).connection
    widget.set_database(db, load_database_info(conn, db), ["people", "logs", "pairs"])
    conn.close()
    return widget


def test_overview_ranks_tables_by_count(overview, qtbot):
    for name, count in (("people", 3), ("logs", 300), ("unknown", 9)):
        overview.set_row_count(name, count)
    assert overview.ranked_names() == ["logs", "people", "pairs"]
    texts = [value.text() for _, value in overview._cards]
    assert sqlite3.sqlite_version in texts and "UTF-8" in texts
    with qtbot.waitSignal(overview.table_requested) as got:
        overview.bar("logs").click()
    assert got.args == ["logs"]
    overview.clear()
    assert overview.ranked_names() == [] and not overview.btn_check.isEnabled()


def test_integrity_check_of_a_sound_file(overview, qtbot):
    overview.btn_check.click()
    assert overview.is_checking
    qtbot.waitUntil(lambda: not overview.is_checking, timeout=5000)
    assert overview.problems == []


def test_integrity_check_reports_damage(tmp_path, qtbot):
    path = tmp_path / "bad.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (a)")
    conn.executemany("INSERT INTO t VALUES (?)", [("x" * 500,) for _ in range(200)])
    conn.execute("CREATE INDEX i ON t(a)")
    conn.commit()
    conn.close()
    data = bytearray(path.read_bytes())
    data[4096 * 3:4096 * 3 + 200] = b"\xff" * 200
    path.write_bytes(data)
    results = []
    job = IntegrityCheckRunnable(str(path))
    job.signals.result.connect(lambda _g, r: results.append(r))
    job.signals.failed.connect(lambda _g, m: results.append([m]))
    job.run()
    assert results and results[0]


def test_integrity_check_can_be_cancelled(overview):
    overview.run_integrity_check()
    overview.cancel_check()
    assert not overview.is_checking and overview.problems is None
    assert overview.check_label.text()
