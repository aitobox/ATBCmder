"""SQLite panel reuse closes the old data source and releases its displayed rows."""

import sqlite3
import weakref
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from shiboken6 import isValid

from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.sqlite_panel import SqlitePanel
from atbcmder.ui.universal_viewer.spreadsheet_panel import VirtualSpreadsheetModel


def make_database(path: Path, marker: str) -> str:
    connection = sqlite3.connect(path)
    try:
        for table in ["items", "other"]:
            connection.execute(f"CREATE TABLE {table} (value TEXT, image BLOB, extra INTEGER)")
            connection.executemany(f"INSERT INTO {table} VALUES (?, ?, ?)", [(f"{marker}-{i}", b"abc", None) for i in range(1200)])
        connection.commit()
    finally:
        connection.close()
    return str(path)


def drain_deletes() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def assert_closed(connection: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_cleanup_releases_rows_selection_and_connection(qtbot: QtBot, tmp_path: Path) -> None:
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(make_database(tmp_path / "data.db", "original"))
    panel.table_view.model().fetchMore()
    old_model = weakref.ref(panel.table_view.model())
    old_selection = panel.table_view.selectionModel()
    connection = panel._conn
    panel.cleanup()
    panel.cleanup()
    drain_deletes()
    assert panel.table_view.model() is None
    assert old_model() is None
    assert not isValid(old_selection)
    assert not panel.findChildren(VirtualSpreadsheetModel)
    assert panel._conn is None
    assert panel._active_cursor is None
    assert_closed(connection)


@pytest.mark.parametrize("kind", ["valid", "empty", "missing", "corrupt", "no-tables"])
def test_reload_closes_old_connection_and_preserves_filter(
    qtbot: QtBot, tmp_path: Path, kind: str
) -> None:
    source = make_database(tmp_path / "first.db", "first")
    target = tmp_path / "next.db"
    if kind == "valid":
        make_database(target, "next")
    elif kind == "empty":
        target.write_bytes(b"")
    elif kind == "corrupt":
        target.write_bytes(b"not a sqlite database")
    elif kind == "no-tables":
        connection = sqlite3.connect(target)
        connection.execute("PRAGMA user_version = 1")
        connection.close()
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(source)
    panel.filter_edit.setText("items")
    panel.search_bar.search_input.setText("first")
    old_connection = panel._conn
    old_model = weakref.ref(panel.table_view.model())
    panel.load(str(target))
    drain_deletes()
    assert_closed(old_connection)
    assert old_model() is None
    assert panel.filter_edit.text() == "items"
    assert panel.search_bar.search_input.text() == "first"
    if kind == "valid":
        assert panel.object_tree.table_names() == ["items"]
        assert panel.table_view.model().index(0, 0).data() == "next-0"
        assert panel.table_view.model().index(0, 1).data() == "<BLOB: 3 B>"
        assert panel.table_view.model().index(0, 2).data() == "NULL"
    else:
        assert panel._conn is None
        assert panel._active_cursor is None
        assert panel.table_view.model().rowCount() == 0
        assert not panel.error_banner.isHidden()
    panel.load(source)
    assert panel.table_view.model().index(0, 0).data() == "first-0"
    panel.cleanup()


def test_twenty_table_switches_remain_bounded_and_copyable(qtbot: QtBot, tmp_path: Path) -> None:
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(make_database(tmp_path / "tables.db", "row"))
    for name in ["other", "items"] * 10:
        old_selection = panel.table_view.selectionModel()
        panel._switch_to_table(name)
        model = panel.table_view.model()
        assert model.rowCount() == 500
        model.fetchMore()
        assert model.rowCount() == 1000
        panel.table_view.setCurrentIndex(model.index(10, 0))
        panel.copy_selection_to_clipboard()
        assert QApplication.clipboard().text() == "row-10"
        drain_deletes()
        assert not isValid(old_selection)
        assert len(panel.findChildren(VirtualSpreadsheetModel)) == 1
    panel.cleanup()


def test_cursor_is_closed_before_database(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    filepath = make_database(tmp_path / "order.db", "row")
    events: list[str] = []
    connect = sqlite3.connect

    class RecordingCursor(sqlite3.Cursor):
        def close(self) -> None:
            events.append("cursor")
            super().close()

    class RecordingConnection(sqlite3.Connection):
        def cursor(self, *args: Any, **kwargs: Any) -> RecordingCursor:
            return super().cursor(factory=RecordingCursor)

        def close(self) -> None:
            events.append("connection")
            super().close()

    def tracked_connect(*args: Any, **kwargs: Any) -> RecordingConnection:
        return connect(*args, factory=RecordingConnection, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", tracked_connect)
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(filepath)
    events.clear()
    panel.cleanup()
    assert events[-1] == "connection"
    assert "cursor" in events[:-1]


def test_dialog_reuses_panel_with_new_database(qtbot: QtBot, tmp_path: Path) -> None:
    first = make_database(tmp_path / "first.sqlite", "first")
    second = make_database(tmp_path / "second.sqlite", "second")
    viewer = UniversalViewerDialog(first)
    qtbot.addWidget(viewer)
    viewer.show()
    panel = viewer.stack.currentWidget()
    qtbot.waitUntil(lambda: panel._conn is not None)
    previous = panel._conn
    viewer.open_file(second)
    assert viewer.stack.currentWidget() is panel
    assert_closed(previous)
    assert panel.table_view.model().index(0, 0).data() == "second-0"
    viewer.close()


def test_table_load_runnable_closes_connection_when_cancelled(tmp_path: Path, monkeypatch) -> None:
    from atbcmder.ui.universal_viewer import sqlite_table_jobs as sp

    filepath = make_database(tmp_path / "cancel_load.sqlite", "row")
    closed = []
    real_open = sp.open_read_only

    def _tracking_open(path: str):
        opened = real_open(path)
        orig_close = opened.connection.close

        class _ConnProxy:
            def __getattr__(self, name: str):
                return getattr(opened.connection, name)

            def cursor(self):
                return opened.connection.cursor()

            def interrupt(self):
                opened.connection.interrupt()

            def close(self):
                closed.append(True)
                orig_close()

        return type(opened)(connection=_ConnProxy(), snapshot=opened.snapshot)  # type: ignore[arg-type]

    monkeypatch.setattr(sp, "open_read_only", _tracking_open)
    job = sp._TableLoadRunnable(filepath, "items", generation=1, batch=10)
    emitted: list[tuple] = []
    job.signals.loaded.connect(lambda *args: emitted.append(args))

    # Cancel right after open_read_only returns by cancelling inside fetchmany via subclass hook
    orig_build = sp.build_table_select_sql

    def _build_and_cancel(*args, **kwargs):
        job.cancel()
        return orig_build(*args, **kwargs)

    monkeypatch.setattr(sp, "build_table_select_sql", _build_and_cancel)
    job.run()

    assert closed == [True]
    assert emitted == []
