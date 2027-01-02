"""SQLite: rough row counts before the exact ones, and export on a worker."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from atbcmder.ui.universal_viewer import sqlite_panel, sqlite_table_jobs
from atbcmder.ui.universal_viewer.sqlite_export import stream_table_rows
from atbcmder.ui.universal_viewer.sqlite_panel import SqlitePanel
from atbcmder.ui.universal_viewer.sqlite_table_jobs import _RowCountRunnable, estimate_row_counts

ROWS = 2500


@pytest.fixture
def database(tmp_path: Path) -> str:
    path = tmp_path / "data.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE big (id INTEGER PRIMARY KEY, name TEXT, data BLOB)")
        conn.execute("CREATE TABLE small (a)")
        conn.execute("CREATE TABLE keyed (k TEXT PRIMARY KEY) WITHOUT ROWID")
        conn.execute("CREATE VIEW seen AS SELECT * FROM big")
        conn.executemany("INSERT INTO big VALUES (?, ?, ?)", ((i, f"n{i}", b"\1") for i in range(1, ROWS + 1)))
        conn.execute("DELETE FROM big WHERE id BETWEEN 100 AND 599")
        conn.execute("INSERT INTO small VALUES (1)")
    conn.close()
    return str(path)


NAMES = ["big", "small", "keyed", "seen", "missing"]


def test_estimates_come_from_row_numbers_or_statistics(database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sqlite_table_jobs, "MIN_ESTIMATED_ROWS", 1000)
    with sqlite3.connect(database) as conn:
        assert estimate_row_counts(conn, NAMES) == {"big": ROWS}  # deleted rows are not noticed
        conn.execute("CREATE INDEX by_name ON big (name)")
        conn.execute("ANALYZE")
        assert estimate_row_counts(conn, NAMES) == {"big": ROWS - 500}
    conn.close()


def test_estimates_arrive_first_and_large_tables_are_counted_last(
    database: str, qapp, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sqlite_table_jobs, "MIN_ESTIMATED_ROWS", 1000)
    seen: list[object] = []
    job = _RowCountRunnable(database, ["big", "small"], 3)
    job.signals.estimated.connect(lambda _generation, counts: seen.append(counts))
    job.signals.counted.connect(lambda _generation, name, count: seen.append((name, count)))
    job.run()
    assert seen == [{"big": ROWS}, ("small", 1), ("big", ROWS - 500)]


def test_panel_marks_estimates(database: str, qtbot) -> None:
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(database)
    panel._cancel_row_counts()
    panel.select_table("big")
    panel._on_rows_estimated(panel._count_generation, {"big": 123456})
    assert "big (~123,456)" in panel.object_tree.table_texts()
    assert panel.row_count_label.text().startswith("~123456")
    bar = panel.overview.bar("big")
    assert bar.count_text() == "~123,456"
    panel._on_rows_estimated(panel._count_generation - 1, {"big": 7})  # too late
    assert bar.count_text() == "~123,456"
    panel._on_row_counted(panel._count_generation, "big", ROWS - 500)
    assert f"big ({ROWS - 500:,})" in panel.object_tree.table_texts()
    assert "~" not in panel.row_count_label.text() and bar.count_text() == f"{ROWS - 500:,}"
    panel.cleanup()


@pytest.fixture
def panel(database: str, qtbot) -> SqlitePanel:
    result = SqlitePanel()
    qtbot.addWidget(result)
    result.load(database)
    result.select_table("big")
    yield result
    result.cleanup()


def _export(panel: SqlitePanel, qtbot, monkeypatch: pytest.MonkeyPatch, path: Path, fmt: str) -> None:
    monkeypatch.setattr(sqlite_panel.QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    panel._export_table_dialog(fmt)
    qtbot.waitUntil(lambda: not panel._export_job.is_running, timeout=5000)


def test_export_dialog_writes_on_a_worker(panel: SqlitePanel, qtbot, monkeypatch, tmp_path: Path) -> None:
    _export(panel, qtbot, monkeypatch, tmp_path / "out.json", "json")
    records = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert len(records) == ROWS - 500 and records[0] == {"id": 1, "name": "n1", "data": "AQ=="}
    assert str(ROWS - 500) in panel.job_bar.label.text() and not panel.job_bar.isHidden()
    panel.job_bar.button.click()
    assert panel.job_bar.isHidden()


def test_cancelled_export_leaves_no_file(panel: SqlitePanel, qtbot, tmp_path: Path) -> None:
    from PySide6.QtCore import QThreadPool

    panel.start_export("csv", str(tmp_path / "out.csv"))
    panel.job_bar.button.click()
    QThreadPool.globalInstance().waitForDone(5000)
    qtbot.wait(20)
    assert not (tmp_path / "out.csv").exists() and panel.job_bar.isHidden()


def test_cancelling_interrupts_a_statement(database: str) -> None:
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE VIEW slow AS SELECT a.id FROM big a, big b, big c ORDER BY a.id + b.id + c.id")
    conn.close()
    with pytest.raises(sqlite3.OperationalError):
        _headers, rows = stream_table_rows(database, "slow", cancelled=lambda: True)
        next(rows)


def test_export_over_the_open_database_is_refused(panel: SqlitePanel, qtbot, monkeypatch, database: str) -> None:
    before = Path(database).read_bytes()
    _export(panel, qtbot, monkeypatch, Path(database), "csv")
    assert Path(database).read_bytes() == before and not panel.error_banner.isHidden()


def test_saving_waits_for_the_export(panel: SqlitePanel, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(panel, "staged_edits", lambda: [object()])
    monkeypatch.setattr(type(panel._export_job), "is_running", property(lambda _self: True))
    monkeypatch.setattr(sqlite_panel, "commit_staged_edits", lambda *_: pytest.fail("must not write"))
    assert panel.save_changes() is False
    assert not panel.error_banner.isHidden()
