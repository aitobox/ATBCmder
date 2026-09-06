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

