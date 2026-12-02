"""Unit tests for SqlitePanel in Universal Viewer."""
from __future__ import annotations

import os
import sqlite3
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.sqlite_panel import SqlitePanel, _format_cell_value
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_format_cell_value():
    assert _format_cell_value(None) == "NULL"
    assert _format_cell_value(b"12345") == "<BLOB: 5 B>"
    assert _format_cell_value("hello") == "hello"
    assert _format_cell_value(123) == "123"


def test_sqlite_panel_load_and_navigate(tmp_path, qapp: QApplication):
    db_path = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, avatar BLOB, bio TEXT)")
    cur.execute("CREATE TABLE posts (id INTEGER PRIMARY KEY, title TEXT, user_id INTEGER)")
    cur.execute("CREATE VIEW v_users AS SELECT id, name FROM users")

    # Insert sample data
    for i in range(1200):
        avatar = b"\x89PNG\r\n\x1a\n" if i % 2 == 0 else None
        bio = f"Bio {i}" if i % 3 != 0 else None
        cur.execute(
            "INSERT INTO users (name, avatar, bio) VALUES (?, ?, ?)",
            (f"User_{i}", avatar, bio),
        )
    cur.execute("INSERT INTO posts (title, user_id) VALUES ('Post 1', 1)")
    conn.commit()
    conn.close()

    panel = SqlitePanel()
    panel.load(db_path)
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    # Verify table list has users, posts, and v_users
    item_texts = [panel.table_list.item(i).text() for i in range(panel.table_list.count())]
    assert any("users" in t for t in item_texts)
    assert any("posts" in t for t in item_texts)
    assert any("v_users" in t for t in item_texts)

    # Select users table
    users_idx = -1
    for i in range(panel.table_list.count()):
        text = panel.table_list.item(i).text()
        if "users" in text and "v_users" not in text:
            users_idx = i
            break
    assert users_idx >= 0
    panel.table_list.setCurrentRow(users_idx)

    model = panel.table_view.model()
    assert model is not None
    assert model.columnCount() == 4
    # Check custom headers
    assert model.headerData(0, Qt.Orientation.Horizontal) == "id"
    assert model.headerData(1, Qt.Orientation.Horizontal) == "name"
    assert model.headerData(2, Qt.Orientation.Horizontal) == "avatar"
    assert model.headerData(3, Qt.Orientation.Horizontal) == "bio"

    # Check lazy loading (batch size 500)
    assert model.rowCount() == 500
    assert model.canFetchMore() is True
    model.fetchMore()
    assert model.rowCount() == 1000
    assert model.canFetchMore() is True
    model.fetchMore()
    assert model.rowCount() == 1200
    assert model.canFetchMore() is False

    # Check BLOB and NULL cell values
    assert model.data(model.index(0, 2), Qt.ItemDataRole.DisplayRole) == "<BLOB: 8 B>"
    assert model.data(model.index(1, 2), Qt.ItemDataRole.DisplayRole) == "NULL"
    assert model.data(model.index(0, 3), Qt.ItemDataRole.DisplayRole) == "NULL"
    assert model.data(model.index(1, 3), Qt.ItemDataRole.DisplayRole) == "Bio 1"

    # Check DDL toggle
    panel.btn_toggle_ddl.setChecked(True)
    assert not panel.ddl_edit.isHidden()
    assert "CREATE TABLE users" in panel.ddl_edit.toPlainText()

    # Switch table to posts
    posts_idx = -1
    for i in range(panel.table_list.count()):
        if "posts" in panel.table_list.item(i).text():
            posts_idx = i
            break
    assert posts_idx >= 0
    panel.table_list.setCurrentRow(posts_idx)
    model_posts = panel.table_view.model()
    assert model_posts.columnCount() == 3
    assert model_posts.headerData(1, Qt.Orientation.Horizontal) == "title"
    assert model_posts.rowCount() == 1

    # Filter tables
    panel.filter_edit.setText("post")
    assert panel.table_list.count() == 1
    assert "posts" in panel.table_list.item(0).text()
    panel.filter_edit.setText("")

    panel.cleanup()
    panel.deleteLater()


def test_sqlite_corrupt_or_empty(tmp_path, qapp: QApplication):
    empty_db = str(tmp_path / "empty.db")
    with open(empty_db, "wb") as f:
        pass

    panel = SqlitePanel()
    panel.load(empty_db)
    assert not panel.error_banner.isHidden()

    corrupt_db = str(tmp_path / "corrupt.db")
    with open(corrupt_db, "wb") as f:
        f.write(b"NOT A SQLITE FILE")

    panel.load(corrupt_db)
    assert not panel.error_banner.isHidden()
    panel.cleanup()
    panel.deleteLater()


def test_dialog_routes_sqlite(tmp_path, qapp: QApplication):
    db_path = str(tmp_path / "sample.sqlite3")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE test (val INT)")
    conn.commit()
    conn.close()

    dlg = UniversalViewerDialog(db_path)
    current = dlg.stack.currentWidget()
    assert isinstance(current, SqlitePanel)
    dlg.close()
    dlg.deleteLater()


def test_sqlite_copy_and_retranslate(tmp_path, qapp: QApplication):
    db_path = str(tmp_path / "copy_test.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE products (id INT, name TEXT, price REAL)")
    conn.execute("INSERT INTO products VALUES (1, 'Widget', 19.99)")
    conn.execute("INSERT INTO products VALUES (2, 'Gadget', 29.50)")
    conn.commit()
    conn.close()

    panel = SqlitePanel()
    panel.load(db_path)
    assert panel.is_loaded is True

    # Select cells (0, 0) to (1, 2)
    model = panel.table_view.model()
    top_left = model.index(0, 0)
    bottom_right = model.index(1, 2)
    from PySide6.QtCore import QItemSelection
    sel = QItemSelection(top_left, bottom_right)
    panel.table_view.selectionModel().select(sel, panel.table_view.selectionModel().SelectionFlag.Select)

    # Trigger copy
    panel.copy_selection_to_clipboard()
    cb_text = QApplication.clipboard().text()
    assert "Widget\t19.99" in cb_text
    assert "Gadget\t29.5" in cb_text

    # Test retranslate_ui
    panel.retranslate_ui()
    assert panel.left_header.text() != ""

    panel.cleanup()
    panel.deleteLater()



# ---------------------------------------------------------------------------
# Read-only hardening, WAL snapshot fallback, async table loads
# ---------------------------------------------------------------------------

def _make_db(path, *, wal: bool = False) -> None:
    conn = sqlite3.connect(str(path))
    if wal:
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE items (id INTEGER, name TEXT)")
    conn.executemany("INSERT INTO items VALUES (?, ?)", [(i, f"n{i}") for i in range(5)])
    conn.execute("CREATE TABLE other (x INTEGER)")
    conn.commit()
    conn.close()


def test_read_only_connection_refuses_writes(tmp_path):
    import pytest
    from atbcmder.ui.universal_viewer.sqlite_readonly import open_read_only
    db = tmp_path / "a.db"
    _make_db(db)
    opened = open_read_only(str(db))
    conn = opened.connection
    assert not opened.snapshot
    assert conn.execute("SELECT count(*) FROM items").fetchone()[0] == 5
    for statement in ("DELETE FROM items", "DROP TABLE items",
                      "CREATE TABLE evil (x)", "ATTACH DATABASE ':memory:' AS m",
                      "PRAGMA query_only = OFF"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(statement)
    conn.close()
    assert sqlite3.connect(str(db)).execute("SELECT count(*) FROM items").fetchone()[0] == 5


def test_wal_database_in_read_only_folder_opens_as_snapshot(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.sqlite_readonly import open_read_only
    folder = tmp_path / "ro"
    folder.mkdir()
    db = folder / "wal.db"
    _make_db(db, wal=True)
    for leftover in (folder / "wal.db-wal", folder / "wal.db-shm"):
        if leftover.exists():
            leftover.unlink()
    folder.chmod(0o555)
    try:
        opened = open_read_only(str(db))
        assert opened.snapshot
        assert opened.connection.execute("SELECT count(*) FROM items").fetchone()[0] == 5
        opened.connection.close()

        panel = SqlitePanel()
        qtbot.addWidget(panel)
        panel.load(str(db))
        assert panel.error_banner.isHidden(), panel.error_label.text()
        assert not panel.notice_label.isHidden()
        panel.cleanup()
        assert panel.notice_label.isHidden()
    finally:
        folder.chmod(0o755)


def test_table_switch_clears_stale_error(tmp_path, qtbot):
    db = tmp_path / "a.db"
    _make_db(db)
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(str(db))
    panel._show_error("old failure")
    assert not panel.error_banner.isHidden()
    panel._switch_to_table("other")
    assert panel.error_banner.isHidden()
    panel.cleanup()


def test_large_databases_load_tables_in_background(tmp_path, qtbot, monkeypatch):
    db = tmp_path / "a.db"
    _make_db(db)
    monkeypatch.setattr(SqlitePanel, "ASYNC_TABLE_LOAD_SIZE", 0)
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(str(db))
    qtbot.waitUntil(lambda: panel.table_view.model() is not None
                    and panel.table_view.model().rowCount() == 5, timeout=5000)
    assert panel._table_conn is not None
    # A superseded load never replaces the current table.
    panel._switch_to_table("other")
    panel._switch_to_table("items")
    qtbot.waitUntil(lambda: not panel._table_jobs, timeout=5000)
    assert panel._current_table == "items"
    assert panel.table_view.model().rowCount() == 5
    panel.cleanup()
    assert panel._table_conn is None


# ---------------------------------------------------------------------------
# Issue #381: SQLite read-only SQL console, LIKE search, sorting, export,
# Cell/BLOB inspector, and Schema Explorer
# ---------------------------------------------------------------------------

def _make_rich_db(path) -> str:
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        'CREATE TABLE departments ('
        '  id INTEGER PRIMARY KEY,'
        '  "dept name" TEXT NOT NULL DEFAULT \'General\''
        ')'
    )
    conn.execute(
        'CREATE TABLE employees ('
        '  id INTEGER PRIMARY KEY,'
        '  name TEXT NOT NULL,'
        '  dept_id INTEGER REFERENCES departments(id) ON UPDATE CASCADE ON DELETE SET NULL,'
        '  meta TEXT,'
        '  avatar BLOB,'
        '  score REAL DEFAULT 0.0'
        ')'
    )
    conn.execute("CREATE UNIQUE INDEX idx_emp_name ON employees(name)")
    conn.execute("CREATE INDEX idx_emp_dept ON employees(dept_id)")
    conn.execute(
        "CREATE TRIGGER trg_emp_audit AFTER INSERT ON employees "
        "BEGIN SELECT 1; END"
    )
    conn.execute("INSERT INTO departments (id, \"dept name\") VALUES (1, 'Engineering'), (2, 'Design')")
    conn.execute(
        "INSERT INTO employees (id, name, dept_id, meta, avatar, score) VALUES (?, ?, ?, ?, ?, ?)",
        (1, "Alice", 1, '{"role": "lead", "skills": ["python", "sql"]}', b"\x00\x01\x02\xFFhello", 98.5),
    )
    conn.execute(
        "INSERT INTO employees (id, name, dept_id, meta, avatar, score) VALUES (?, ?, ?, ?, ?, ?)",
        (2, "Bob", 2, "plain bio text", None, 72.0),
    )
    conn.commit()
    conn.close()
    return str(path)


def test_authorizer_blocks_all_write_and_admin_operations(tmp_path):
    from atbcmder.ui.universal_viewer.sqlite_readonly import open_read_only

    db = _make_rich_db(tmp_path / "sandbox.db")
    opened = open_read_only(db)
    conn = opened.connection
    try:
        # Read-only statements succeed
        assert conn.execute("SELECT count(*) FROM employees").fetchone()[0] == 2
        assert conn.execute('PRAGMA table_info("employees")').fetchall()
        assert conn.execute(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 5) SELECT sum(x) FROM c"
        ).fetchone()[0] == 15

        # Every mutating / DDL / attach / transaction / write-PRAGMA statement is denied
        forbidden = (
            "INSERT INTO departments VALUES (99, 'Hack')",
            "UPDATE employees SET name = 'Evil' WHERE id = 1",
            "DELETE FROM employees",
            "CREATE TABLE evil (a INT)",
            "DROP TABLE employees",
            "ALTER TABLE employees ADD COLUMN x INT",
            "ATTACH DATABASE ':memory:' AS mem",
            "REINDEX employees",
            "VACUUM",
            "SAVEPOINT sp1",
            "BEGIN IMMEDIATE",
            "PRAGMA query_only = OFF",
            "PRAGMA writable_schema = ON",
            "PRAGMA user_version = 99",
            "PRAGMA journal_mode = DELETE",
        )
        for stmt in forbidden:
            with pytest.raises(sqlite3.DatabaseError):
                conn.execute(stmt)
    finally:
        conn.close()


def test_sql_query_console_execute_history_sort_export_and_cancel(tmp_path, qtbot):
    import csv
    import json
    from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
    from atbcmder.ui.universal_viewer.highlighter_pygments import PygmentsHighlighter

    db = _make_rich_db(tmp_path / "console.db")
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(db)

    console = panel.sql_console
    assert isinstance(console.editor, CodeViewerWidget)
    assert not console.editor.isReadOnly()
    assert isinstance(console.highlighter, PygmentsHighlighter)
    assert "sql" in console.highlighter.current_language.lower()

    # Run a valid read-only query
    console.set_query("SELECT id, name, score FROM employees ORDER BY id ASC")
    console.execute_current_query()
    qtbot.waitUntil(lambda: console.last_result is not None and not console.is_running, timeout=5000)

    assert len(console.last_result.rows) == 2
    assert "ms" in console.status_label.text()
    assert "2" in console.status_label.text()
    assert console.result_view.model().rowCount() == 2

    # Query history records and recalls past queries
    assert len(console.query_history) == 1
    console.set_query("SELECT count(*) AS total FROM departments")
    console.execute_current_query()
    qtbot.waitUntil(lambda: console.last_result is not None and console.last_result.headers == ["total"], timeout=5000)
    assert len(console.query_history) == 2
    # Select the earlier query from history dropdown (index 2 = 2nd history item)
    console._on_history_selected(2)
    assert "employees" in console.editor.toPlainText()

    # Re-run employees query, test sorting and export
    console.execute_current_query()
    qtbot.waitUntil(lambda: console.last_result is not None and console.last_result.headers == ["id", "name", "score"], timeout=5000)
    console.result_view.sortByColumn(2, Qt.SortOrder.AscendingOrder)
    assert console.result_view.model().index(0, 1).data() == "Bob"
    console.result_view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    assert console.result_view.model().index(0, 1).data() == "Alice"

    # Export query results to CSV, JSON, SQL
    csv_out = str(tmp_path / "res.csv")
    json_out = str(tmp_path / "res.json")
    sql_out = str(tmp_path / "res.sql")
    assert console.export_results_to_path("csv", csv_out) == 2
    assert console.export_results_to_path("json", json_out) == 2
    assert console.export_results_to_path("sql", sql_out) == 2
    with open(csv_out, encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == ["id", "name", "score"]
    assert len(rows) == 3
    parsed = json.loads((tmp_path / "res.json").read_text(encoding="utf-8"))
    assert len(parsed) == 2 and parsed[0]["name"] == "Alice"
    sql_text = (tmp_path / "res.sql").read_text(encoding="utf-8")
    assert 'INSERT INTO "query_result"' in sql_text

    # Write query is refused by the read-only sandbox
    console.execute_query("DELETE FROM employees")
    qtbot.waitUntil(lambda: not console.is_running and bool(console._last_error), timeout=5000)
    assert "not authorized" in console._last_error.lower() or "readonly" in console._last_error.lower()

    # Long-running recursive query can be safely interrupted via cancel_query()
    console.execute_query(
        "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM cnt WHERE x < 50000000) "
        "SELECT sum(x) FROM cnt"
    )
    qtbot.wait(30)
    console.cancel_query()
    assert not console.is_running
    assert console._was_cancelled

    panel.cleanup()


def test_full_table_background_like_search_beyond_first_batch(tmp_path, qtbot):
    db_path = str(tmp_path / "big_search.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE logs (id INTEGER PRIMARY KEY, msg TEXT)")
    conn.executemany(
        "INSERT INTO logs (msg) VALUES (?)",
        [(f"entry_{i}_special_100%" if i == 1150 else f"regular_row_{i}",) for i in range(1200)],
    )
    conn.commit()
    conn.close()

    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(db_path)
    # Only first 500 rows are initially loaded in VirtualSpreadsheetModel
    assert panel.table_view.model().rowCount() == 500

    # Full-table background LIKE search finds row 1150 (with literal '%' escaped!)
    panel.search_table_full("1150_special_100%")
    qtbot.waitUntil(lambda: not panel.is_searching and panel.table_view.model().rowCount() == 1, timeout=5000)
    assert panel.table_view.model().index(0, 1).data() == "entry_1150_special_100%"
    assert "1/1" in panel.search_bar.match_label.text()

    # Clearing search restores full table
    panel.search_table_full("")
    assert panel.table_view.model().rowCount() == 500
    panel.cleanup()


def test_clickable_column_order_by_sorting_and_full_table_export(tmp_path, qtbot):
    import json

    db_path = str(tmp_path / "sort_export.db")
    conn = sqlite3.connect(db_path)
    conn.execute('CREATE TABLE items (id INTEGER, "item ""label""" TEXT, payload BLOB)')
    conn.executemany(
        'INSERT INTO items VALUES (?, ?, ?)',
        [(i, f"val_{999 - i:04d}", b"\xDE\xAD" if i == 0 else None) for i in range(600)],
    )
    conn.commit()
    conn.close()

    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(db_path)

    # Click header column 1 (with embedded quote in identifier) -> ASC
    panel._on_header_clicked(1)
    assert panel.sort_column == 'item "label"'
    assert panel.sort_order == Qt.SortOrder.AscendingOrder
    assert panel.table_view.model().index(0, 1).data() == "val_0400"

    # Click again -> DESC
    panel._on_header_clicked(1)
    assert panel.sort_order == Qt.SortOrder.DescendingOrder
    assert panel.table_view.model().index(0, 1).data() == "val_0999"

    # Export ALL 600 rows (beyond 500 lazy batch) to CSV, JSON, SQL
    csv_path = tmp_path / "items.csv"
    json_path = tmp_path / "items.json"
    sql_path = tmp_path / "items.sql"
    assert panel.export_current_table("csv", str(csv_path)) == 600
    assert panel.export_current_table("json", str(json_path)) == 600
    assert panel.export_current_table("sql", str(sql_path)) == 600

    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(parsed) == 600
    assert parsed[0]['item "label"'] == "val_0999"
    sql_dump = sql_path.read_text(encoding="utf-8")
    assert "X'DEAD'" in sql_dump
    assert 'INSERT INTO "items"' in sql_dump

    panel.cleanup()


def test_cell_blob_inspector_json_image_hex_and_save(tmp_path, qtbot):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage
    from atbcmder.ui.universal_viewer.sqlite_inspector import CellBlobInspectorDialog

    # 1. JSON cell
    dlg_json = CellBlobInspectorDialog("meta", '{"k": [1, 2, 3]}')
    qtbot.addWidget(dlg_json)
    assert dlg_json.has_json_tab is True
    assert dlg_json.has_image_tab is False
    assert '"k": [' in dlg_json.json_edit.toPlainText()

    # 2. Image BLOB cell (real PNG bytes)
    img = QImage(8, 6, QImage.Format.Format_RGBA8888)
    img.fill(QColor("#336699"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    png_bytes = bytes(buf.data())

    dlg_img = CellBlobInspectorDialog("avatar", png_bytes)
    qtbot.addWidget(dlg_img)
    assert dlg_img.has_image_tab is True
    assert "8 × 6 px" in dlg_img.image_info_label.text()
    assert "89 50 4E 47" in dlg_img.hex_edit.toPlainText()

    # Save BLOB writes exact raw bytes
    saved_path = tmp_path / "avatar.png"
    assert dlg_img.save_blob_to_path(str(saved_path)) is True
    assert saved_path.read_bytes() == png_bytes

    # 3. Binary BLOB via SqlitePanel.create_cell_inspector
    db = _make_rich_db(tmp_path / "inspect.db")
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(db)
    # Select employees table
    for i in range(panel.table_list.count()):
        if panel.table_list.item(i).data(Qt.ItemDataRole.UserRole) == "employees":
            panel.table_list.setCurrentRow(i)
            break
    model = panel.table_view.model()
    dlg_blob = panel.create_cell_inspector(model.index(0, 4))
    assert dlg_blob is not None
    qtbot.addWidget(dlg_blob)
    assert dlg_blob.raw_bytes == b"\x00\x01\x02\xFFhello"
    assert "00 01 02 FF" in dlg_blob.hex_edit.toPlainText()
    panel.cleanup()


def test_schema_explorer_populates_columns_indexes_fks_triggers_and_i18n(tmp_path, qtbot):
    from atbcmder.core.i18n import change_language

    db = _make_rich_db(tmp_path / "schema.db")
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(db)
    for i in range(panel.table_list.count()):
        if panel.table_list.item(i).data(Qt.ItemDataRole.UserRole) == "employees":
            panel.table_list.setCurrentRow(i)
            break

    se = panel.schema_explorer
    assert se.columns_table.rowCount() == 6
    assert se.indexes_table.rowCount() >= 2
    assert se.fks_table.rowCount() == 1
    assert se.fks_table.item(0, 2).text() == "departments"
    assert se.fks_table.item(0, 4).text() == "CASCADE"
    assert se.fks_table.item(0, 5).text() == "SET NULL"
    assert se.triggers_table.rowCount() == 1
    assert se.triggers_table.item(0, 0).text() == "trg_emp_audit"
    assert "CREATE TABLE employees" in se.ddl_view.toPlainText()
    assert "CREATE TRIGGER trg_emp_audit" in se.ddl_view.toPlainText()

    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.view_tabs.tabText(0) == "数据"
        assert panel.view_tabs.tabText(1) == "表结构"
        assert panel.view_tabs.tabText(2) == "SQL 控制台"
        assert panel.sql_console.btn_run.text() == "运行查询"
    finally:
        change_language("en")
        panel.retranslate_ui()

    panel.cleanup()
