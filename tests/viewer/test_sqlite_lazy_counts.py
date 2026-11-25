"""Issue #204: SQLite row counts are computed off the GUI thread and never block load()."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer import sqlite_panel as sp
from atbcmder.ui.universal_viewer.sqlite_panel import ROW_COUNT_PENDING, SqlitePanel


def _make_db(path: Path, rows: int = 25) -> str:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("CREATE TABLE empty_t (id INTEGER)")
    conn.execute("CREATE VIEW v_items AS SELECT id FROM items")
    conn.executemany("INSERT INTO items (name) VALUES (?)", [(f"n{i}",) for i in range(rows)])
    conn.commit()
    conn.close()
    return str(path)


def _wait_counts(panel: SqlitePanel, app: QApplication) -> None:
    QThreadPool.globalInstance().waitForDone(5000)
    for _ in range(20):
        app.processEvents()
        if all(c != ROW_COUNT_PENDING for _, _, c, _ in panel._all_objects):
            return


def _texts(panel: SqlitePanel) -> list[str]:
    return [panel.table_list.item(i).text() for i in range(panel.table_list.count())]


def test_load_does_not_count_on_gui_thread(tmp_path: Path, qapp, monkeypatch) -> None:
    gui_counts: list[str] = []
    real_run = sp._RowCountRunnable.run

    def tracking_run(self) -> None:  # noqa: ANN001
        if threading.current_thread() is threading.main_thread():
            gui_counts.append("main")
        real_run(self)

    monkeypatch.setattr(sp._RowCountRunnable, "run", tracking_run)
    panel = SqlitePanel()
    panel.load(_make_db(tmp_path / "a.db"))
    # Straight after load the list is populated but counts are still pending.
    assert panel.table_list.count() == 3
    _wait_counts(panel, qapp)
    assert gui_counts == []
    panel.cleanup()


def test_counts_arrive_and_update_list_and_label(tmp_path: Path, qapp) -> None:
    panel = SqlitePanel()
    panel.load(_make_db(tmp_path / "b.db", rows=1234))
    _wait_counts(panel, qapp)
    counts = {name: c for _, name, c, _ in panel._all_objects}
    assert counts == {"items": 1234, "empty_t": 0, "v_items": 1234}
    texts = _texts(panel)
    assert "[T] items (1,234)" in texts
    assert "[T] empty_t (0)" in texts
    assert "[V] v_items (1,234)" in texts
    assert panel._current_table == "empty_t"  # tables sort first, then by name
    assert panel.row_count_label.text() != ""
    # The row selection must survive in-place count updates.
    assert panel.table_list.currentRow() == 0
    panel.cleanup()


def test_stale_results_are_ignored(tmp_path: Path, qapp) -> None:
    panel = SqlitePanel()
    panel.load(_make_db(tmp_path / "c.db"))
    old_generation = panel._count_generation
    panel._cancel_row_counts()
    panel._on_row_counted(old_generation, "items", 999)
    assert all(c != 999 for _, _, c, _ in panel._all_objects)
    QThreadPool.globalInstance().waitForDone(5000)
    qapp.processEvents()
    assert all(c == ROW_COUNT_PENDING for _, _, c, _ in panel._all_objects)
    panel.cleanup()


def test_cancel_before_run_skips_work(tmp_path: Path) -> None:
    job = sp._RowCountRunnable(_make_db(tmp_path / "d.db"), ["items"], 1)
    got: list[tuple[int, str, int]] = []
    job.signals.counted.connect(lambda g, n, c: got.append((g, n, c)))
    job.cancel()
    job.run()
    assert got == []


def test_unreadable_database_reports_unknown(tmp_path: Path) -> None:
    bogus = tmp_path / "e.db"
    bogus.write_bytes(b"not a database at all" * 10)
    job = sp._RowCountRunnable(str(bogus), ["items"], 7)
    got: list[tuple[int, str, int]] = []
    job.signals.counted.connect(lambda g, n, c: got.append((g, n, c)))
    job.run()
    assert got == [(7, "items", sp.ROW_COUNT_UNKNOWN)]


def test_cleanup_cancels_running_job(tmp_path: Path, qapp) -> None:
    panel = SqlitePanel()
    panel.load(_make_db(tmp_path / "f.db"))
    job = panel._count_job
    assert job is not None
    panel.cleanup()
    assert job._cancelled is True
    assert panel._count_job is None
    QThreadPool.globalInstance().waitForDone(5000)
