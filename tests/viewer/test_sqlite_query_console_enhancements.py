"""SQL Console ergonomics (#492): completion, formatting, query plans, favorites, Markdown export."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from atbcmder.core.config import Config
from atbcmder.ui.universal_viewer import sqlite_query_console as console_module
from atbcmder.ui.universal_viewer.sqlite_query_console import SqlQueryConsoleWidget, load_favorites


@pytest.fixture
def console(tmp_path: Path, qtbot):
    path = tmp_path / "c.db"
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE employees (id INTEGER PRIMARY KEY, name TEXT, "home town" TEXT)')
    conn.executemany("INSERT INTO employees VALUES (?, ?, ?)", [(1, "Ann", "a|b"), (2, "Bob", None)])
    conn.commit()
    conn.close()
    Config().set("viewer", "sqlite_favorite_queries", "[]")
    widget = SqlQueryConsoleWidget()
    qtbot.addWidget(widget)
    widget.resize(900, 500)
    widget.show()
    widget.set_database(str(path))
    widget.editor.set_schema({"employees": ["id", "name", "home town"], "order": ["x"]})
    yield widget
    widget.cleanup()


def run(console, qtbot, action) -> None:
    action()
    qtbot.waitUntil(lambda: not console.is_running, timeout=5000)


def test_completion_words_come_from_schema_and_sqlite(console):
    words = console.editor.completion_words()
    assert {"employees", "name", '"home town"', '"order"', "SELECT", "json_extract"} <= set(words)
    assert "home town" not in words and len(words) == len(set(words))


def test_typing_opens_completion_and_inserts_the_choice(console, qtbot):
    qtbot.keyClicks(console.editor, "SELECT * FROM e")
    assert not console.editor.completer.popup().isVisible()
    qtbot.keyClicks(console.editor, "m")
    assert console.editor.completer.popup().isVisible()
    assert console.editor.completer.currentCompletion() == "employees"
    qtbot.keyClick(console.editor.completer.popup(), Qt.Key.Key_Return)
    assert console.editor.toPlainText() == "SELECT * FROM employees"
    assert not console.editor.completer.popup().isVisible()


def test_completion_replaces_a_quoted_fragment(console, qtbot):
    console.set_query('SELECT "ho')
    cursor = console.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    console.editor.setTextCursor(cursor)
    qtbot.keyClick(console.editor, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
    assert console.editor.completer.popup().isVisible()
    console.editor.insert_completion(console.editor.completer.currentCompletion())
    assert console.editor.toPlainText() == 'SELECT "home town"'


def test_format_button_is_one_undo_step(console):
    console.set_query("select id from employees where id=1")
    console.btn_format.click()
    assert console.editor.toPlainText() == "SELECT id\nFROM employees\nWHERE id = 1"
    console.editor.undo()
    assert console.editor.toPlainText() == "select id from employees where id=1"


@pytest.mark.parametrize("prefix", ["", "EXPLAIN ", "explain query plan "])
def test_explain_shows_the_plan_without_recording_history(console, qtbot, prefix):
    console.set_query(prefix + "SELECT * FROM employees WHERE id = 1")
    run(console, qtbot, console.btn_explain.click)
    assert console.last_result.headers[-1] == "detail"
    assert "employees" in console.last_result.rows[0][-1]
    assert console.query_history == []


def test_explain_cannot_write(console, qtbot):
    console.set_query("DELETE FROM employees")
    run(console, qtbot, console.btn_explain.click)
    assert console._last_error


def test_favorites_persist_across_consoles(console, qtbot):
    query = "SELECT 'a  b'\nFROM employees -- <&>"
    console.set_query(query)
    console._rebuild_favorites_menu()
    console.favorites_menu.actions()[0].trigger()
    Config().load()
    assert load_favorites() == [query]

    other = SqlQueryConsoleWidget()
    qtbot.addWidget(other)
    assert other.favorites == [query]
    other._rebuild_favorites_menu()
    other.favorites_menu.actions()[-1].trigger()
    assert other.editor.toPlainText() == query
    assert other.toggle_favorite(query) is False
    assert load_favorites() == []


def test_damaged_or_failing_favorites_are_survivable(console, monkeypatch):
    for bad in ("{", "3", '[1, null, "SELECT 1"]'):
        Config().set("viewer", "sqlite_favorite_queries", bad)
        assert load_favorites() in ([], ["SELECT 1"])

    def fail(_queries):
        raise OSError("disk full")

    monkeypatch.setattr(console_module, "save_favorites", fail)
    console.toggle_favorite("SELECT 2")
    assert "disk full" in console.status_label.text()


def test_result_selection_is_reported(console, qtbot):
    console.set_query("SELECT id, name FROM employees ORDER BY id")
    run(console, qtbot, console.execute_current_query)
    with qtbot.waitSignal(console.cell_selected) as got:
        console.result_view.setCurrentIndex(console.result_view.model().index(1, 1))
    assert got.args == [["id", "name"], [2, "Bob"], 1]


def test_markdown_export(console, qtbot, tmp_path):
    console.set_query('SELECT name, "home town" FROM employees ORDER BY id')
    run(console, qtbot, console.execute_current_query)
    out = tmp_path / "r.md"
    assert console.export_results_to_path("md", str(out)) == 2
    assert out.read_text(encoding="utf-8").splitlines()[2:] == ["| Ann | a\\|b |", "| Bob | NULL |"]
