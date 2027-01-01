"""SQLite workbench integration (#493): editing, guards, navigation, and compact mode."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from PySide6.QtCore import QItemSelectionModel, QPoint, Qt
from PySide6.QtWidgets import QLineEdit
from shiboken6 import isValid

from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer import sqlite_panel as panel_module
from atbcmder.ui.universal_viewer.dialog import MODE_HEX, MODE_PREVIEW, MODE_TEXT, UniversalViewerDialog
from atbcmder.ui.universal_viewer.sqlite_inspector_drawer import TAB_CELL, TAB_STATS
from atbcmder.ui.universal_viewer.sqlite_panel import (
    TAB_CONSOLE,
    TAB_DATA,
    TAB_SCHEMA,
    TAB_SEARCH,
    SqlitePanel,
)
from atbcmder.ui.universal_viewer.sqlite_pending_bar import UnsavedChoice
from atbcmder.ui.universal_viewer.sqlite_query_builder import FilterCondition, FilterOp, SortSpec
from atbcmder.ui.universal_viewer.sqlite_writer import EditBlock


def make_db(path: Path, orders: int = 1200) -> str:
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("""
            CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, city TEXT);
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY, customer INTEGER REFERENCES customers, total REAL,
                note TEXT, doubled AS (total * 2));
            CREATE TABLE plain (v TEXT);
            CREATE INDEX idx_orders ON orders(customer);
            CREATE VIEW v_orders AS SELECT id, note FROM orders;
            INSERT INTO customers VALUES (1, 'Ann', 'Oslo'), (2, 'Bob', 'Rome');
            INSERT INTO plain VALUES ('first'), ('second');
        """)
        conn.executemany(
            "INSERT INTO orders (id, customer, total, note) VALUES (?, ?, ?, ?)",
            [(i, i % 2 + 1, i * 1.5, f"note {i}") for i in range(1, orders + 1)])
        conn.commit()
    return str(path)


def query(db: str, sql: str) -> list[tuple]:
    with closing(sqlite3.connect(db)) as conn:
        return conn.execute(sql).fetchall()


class Answers:
    """Scripted replies to the unsaved-changes prompt."""

    def __init__(self) -> None:
        self.reply = UnsavedChoice.CANCEL
        self.asked = 0

    def __call__(self, _parent, _table, _count) -> UnsavedChoice:
        self.asked += 1
        return self.reply


@pytest.fixture
def answers(monkeypatch) -> Answers:
    instance = Answers()
    monkeypatch.setattr(panel_module, "ask_unsaved_changes", instance)
    return instance


@pytest.fixture
def db(tmp_path: Path) -> str:
    return make_db(tmp_path / "shop.db")


@pytest.fixture
def panel(db, qtbot, answers):
    widget = SqlitePanel()
    qtbot.addWidget(widget)
    widget.resize(1100, 700)
    widget.load(db)
    yield widget
    widget.cleanup()


def unlock(panel: SqlitePanel, table: str = "orders"):
    assert panel.select_table(table)
    panel.btn_edit.setChecked(True)
    assert panel.is_editing
    return panel.table_view.model()


def stage(panel: SqlitePanel, row: int = 0, col: int = 3, value: object = "edited") -> None:
    assert panel.table_view.model().stage_edit(row, col, value)


# ---------------------------------------------------------------------------
# Editing
# ---------------------------------------------------------------------------

def test_edit_save_round_trip_with_a_half_read_grid(panel, db):
    model = unlock(panel)
    assert model.canFetchMore()  # the open cursor must not block our own commit
    panel.table_view.setCurrentIndex(model.index(2, 3))
    stage(panel, 2, 3, "edited")
    stage(panel, 2, 2, None)
    assert not panel.pending_bar.isHidden() and "2" in panel.pending_bar.label.text()
    panel.pending_bar.btn_save.click()
    assert query(db, "SELECT total, note FROM orders WHERE id = 3") == [(None, "edited")]
    assert panel.pending_bar.isHidden() and panel.error_banner.isHidden()
    model = panel.table_view.model()
    assert model.index(2, 3).data() == "edited" and not model.has_staged_edits
    assert model.index(2, 4).data() == "NULL"  # the generated column was read again
    assert panel.table_view.currentIndex().row() == 2 and panel.is_editing


def test_rows_beyond_the_first_batch_and_rowid_tables(panel, db):
    model = unlock(panel)
    model.fetchMore()
    panel.table_view.setCurrentIndex(model.index(900, 3))
    stage(panel, 900, 3, "far")
    assert panel.save_changes()
    assert query(db, "SELECT id FROM orders WHERE note = 'far'") == [(901,)]
    assert panel.table_view.currentIndex().row() == 900
    unlock(panel, "plain")
    stage(panel, 1, 0, "2nd")
    assert panel.save_changes()
    assert query(db, "SELECT v FROM plain ORDER BY rowid") == [("first",), ("2nd",)]


def test_conflict_keeps_edits_staged_and_writes_nothing(panel, db, answers):
    unlock(panel, "customers")
    stage(panel, 0, 1, "mine")
    stage(panel, 1, 1, "mine too")
    with closing(sqlite3.connect(db)) as other:
        other.execute("UPDATE customers SET name = 'theirs' WHERE id = 1")
        other.commit()
    assert not panel.save_changes()
    assert not panel.error_banner.isHidden()
    assert query(db, "SELECT name FROM customers") == [("theirs",), ("Bob",)]
    model = panel.table_view.model()
    assert len(panel.staged_edits()) == 2 and model.original_value(0, 1) == "theirs"
    answers.reply = UnsavedChoice.SAVE
    assert not panel.confirm_close()  # a failed save must not let the window close
    stage(panel, 0, 1, "merged")  # editing the refreshed value resolves the conflict
    assert panel.save_changes()
    assert query(db, "SELECT name FROM customers") == [("merged",), ("mine too",)]


def test_unencodable_text_is_reported_and_stays_staged(panel, db):
    unlock(panel, "customers")
    stage(panel, 0, 1, "bad \ud800")
    assert not panel.save_changes()
    assert not panel.error_banner.isHidden() and len(panel.staged_edits()) == 1
    assert query(db, "SELECT name FROM customers WHERE id = 1") == [("Ann",)]


def test_another_viewer_on_the_same_file_does_not_block_saving(panel, db, qtbot):
    other = SqlitePanel()
    qtbot.addWidget(other)
    other.load(db)
    other.select_table("orders")
    assert other.table_view.model().canFetchMore()
    unlock(panel)
    stage(panel)
    assert panel.save_changes(), panel.error_label.text()
    assert other.table_view.model().index(0, 3).data() == "edited"
    other.cleanup()


def test_inline_editor_is_committed_before_the_guard(panel, answers):
    model = unlock(panel)
    panel.show()
    panel.table_view.setCurrentIndex(model.index(0, 3))
    panel.table_view.edit(model.index(0, 3))
    editor = panel.table_view.findChild(QLineEdit)
    editor.setText("typed")
    editor.setModified(True)
    assert not panel.confirm_close()
    assert answers.asked == 1 and panel.staged_edits()[0].new_value == "typed"


def test_undo_discard_and_preview(panel, monkeypatch):
    model = unlock(panel)
    stage(panel, 0, 3, "a")
    stage(panel, 1, 3, "b")
    shown = []
    monkeypatch.setattr(panel_module.SqlPreviewDialog, "exec", lambda dialog: shown.append(dialog.editor.toPlainText()))
    panel.pending_bar.btn_preview.click()
    assert shown[0].count("UPDATE") == 2
    panel.pending_bar.btn_undo.click()
    assert len(panel.staged_edits()) == 1
    panel.pending_bar.btn_discard.click()
    assert panel.staged_edits() == [] and model.index(0, 3).data() == "note 1"
    assert panel.pending_bar.isHidden()


def test_editing_is_refused_where_rows_cannot_be_written(panel, db, tmp_path):
    assert panel.select_table("v_orders")
    assert panel._eligibility.block is EditBlock.VIEW
    assert not panel.btn_edit.isEnabled() and panel.btn_edit.toolTip()
    unlock(panel)
    stage(panel)
    Path(db).chmod(0o444)
    try:
        assert not panel.save_changes()
        assert panel.staged_edits() and not panel.error_banner.isHidden()
    finally:
        Path(db).chmod(0o644)


def test_unlock_does_not_carry_over_to_another_file(panel, tmp_path):
    unlock(panel)
    panel.load(make_db(tmp_path / "second.db", orders=3))
    panel.select_table("orders")
    assert panel.btn_edit.isEnabled() and not panel.is_editing


# ---------------------------------------------------------------------------
# Guards inside the panel
# ---------------------------------------------------------------------------

def leave_by_sort(panel):
    panel._on_header_clicked(0, additive=False)


def leave_by_filter(panel):
    panel.filter_bar.add_condition(FilterCondition("id", FilterOp.GT, 5))


def leave_by_find(panel):
    panel.search_table_full("note 1150")


def leave_by_result(panel):
    panel._open_search_result("customers", None, "name", "Bob")


def leave_by_fk(panel):
    panel.follow_foreign_key(0, 1)


LEAVING = [
    lambda p: p.select_table("customers"), leave_by_sort, leave_by_filter, leave_by_find, leave_by_result,
    leave_by_fk, lambda p: p.show_overview(), lambda p: p.btn_edit.setChecked(False), lambda p: p.confirm_close(),
]


@pytest.mark.parametrize("leave", LEAVING)
def test_cancel_keeps_everything_in_place(panel, answers, leave):
    model = unlock(panel)
    stage(panel)
    leave(panel)
    assert answers.asked == 1
    assert panel.table_view.model() is model and len(panel.staged_edits()) == 1
    assert panel._current_table == "orders" and panel.page_stack.currentIndex() == 0
    assert panel.object_tree.current_object().name == "orders"
    assert not panel.filter_bar.is_active and panel.sort_column is None
    assert panel.search_bar.search_input.text() == "" and panel.is_editing
    assert not panel._history


@pytest.mark.parametrize("leave", LEAVING)
def test_save_then_leave(panel, answers, db, leave):
    unlock(panel)
    stage(panel)
    answers.reply = UnsavedChoice.SAVE
    leave(panel)
    assert answers.asked == 1 and panel.staged_edits() == []
    assert query(db, "SELECT note FROM orders WHERE id = 1") == [("edited",)]


def test_discard_then_leave(panel, answers, db):
    unlock(panel)
    stage(panel)
    answers.reply = UnsavedChoice.DISCARD
    assert panel.select_table("customers")
    assert panel._current_table == "customers" and panel.staged_edits() == []
    assert query(db, "SELECT note FROM orders WHERE id = 1") == [("note 1",)]


def test_tree_click_prompts_after_the_event(panel, answers, qtbot):
    unlock(panel)
    stage(panel)
    panel.object_tree.setCurrentItem(panel.object_tree.item_for("customers"))
    assert panel.object_tree.current_object().name == "orders" and answers.asked == 0
    answers.reply = UnsavedChoice.DISCARD
    qtbot.waitUntil(lambda: panel._current_table == "customers", timeout=3000)
    assert panel.object_tree.current_object().name == "customers"


def test_leaving_quick_find_results_is_guarded(panel, answers, qtbot):
    unlock(panel)
    panel.search_table_full("note 1150")
    qtbot.waitUntil(lambda: not panel.is_searching, timeout=5000)
    stage(panel, 0, 3, "found")
    panel.search_bar.search_input.setText("")
    assert answers.asked == 1 and panel.search_bar.search_input.text() == "note 1150"
    assert panel.staged_edits()
    answers.reply = UnsavedChoice.SAVE
    panel.search_bar.search_input.setText("")
    assert query(panel.filepath, "SELECT note FROM orders WHERE id = 1150") == [("found",)]
    assert panel.table_view.model().rowCount() == 500


# ---------------------------------------------------------------------------
# Host guards
# ---------------------------------------------------------------------------

@pytest.fixture
def viewer(db, qtbot, answers, tmp_path):
    second = make_db(tmp_path / "zweite.db", orders=3)
    dialog = UniversalViewerDialog(db, file_list=[db, second])
    qtbot.addWidget(dialog)
    dialog.show()
    panel = dialog._current_panel()
    unlock(panel)
    stage(panel)
    yield dialog, panel, second
    answers.reply = UnsavedChoice.DISCARD
    if isValid(dialog):
        dialog.close()


def test_dialog_cancel_keeps_file_panel_and_window(viewer, db, answers):
    dialog, panel, second = viewer
    assert dialog.open_file(second) is False
    dialog.navigate_next_file()
    assert dialog.filepath == db == dialog.navigator.current_file
    dialog.set_view_mode(MODE_HEX)
    assert dialog._action_preview_mode.isChecked()
    dialog.set_view_mode(MODE_TEXT)
    assert dialog._action_preview_mode.isChecked()
    assert dialog.close() is False
    assert dialog.isVisible() and dialog._current_panel() is panel
    assert answers.asked == 5 and len(panel.staged_edits()) == 1


def test_dialog_save_on_navigation_and_mode_switch(viewer, db, answers):
    dialog, _, second = viewer
    answers.reply = UnsavedChoice.SAVE
    dialog.navigate_next_file()
    assert dialog.filepath == second and answers.asked == 1
    assert query(db, "SELECT note FROM orders WHERE id = 1") == [("edited",)]
    panel = dialog._current_panel()
    unlock(panel)
    stage(panel, 0, 3, "second file")
    dialog.set_view_mode(MODE_HEX)
    assert dialog.current_view_mode() == MODE_HEX
    assert query(second, "SELECT note FROM orders WHERE id = 1") == [("second file",)]
    dialog.set_view_mode(MODE_PREVIEW)
    assert isinstance(dialog._current_panel(), SqlitePanel) and answers.asked == 2


def test_dialog_close_discards_when_asked(viewer, db, answers):
    dialog, _, _ = viewer
    answers.reply = UnsavedChoice.DISCARD
    assert dialog.close() is True
    assert query(db, "SELECT note FROM orders WHERE id = 1") == [("note 1",)]


def test_main_window_close_is_cancelled_by_a_viewer(viewer, qtbot, answers, monkeypatch):
    from PySide6.QtGui import QCloseEvent

    from atbcmder.ui.main_window import MainWindow

    dialog, _, _ = viewer

    class Host:
        """Only what _close_event touches before it asks the viewers."""
        _open_viewers = [dialog]
        _open_editors: list = []

        def _has_active_operations(self):
            return False

        def _should_quit_after_close(self):
            raise AssertionError("closing went on despite unsaved edits")

    event = QCloseEvent()
    MainWindow._close_event(Host(), event)
    assert not event.isAccepted() and dialog.isVisible()


def test_view_state_survives_a_mode_switch(db, qtbot):
    dialog = UniversalViewerDialog(db)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog._current_panel().show_inspector(TAB_CELL)
    dialog.set_view_mode(MODE_HEX)
    dialog.set_view_mode(MODE_PREVIEW)
    drawer = dialog._current_panel().inspector_drawer
    assert drawer.isVisible() and drawer.tabs.currentIndex() == TAB_CELL
    dialog.close()


# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------

def test_foreign_key_jump_and_back(panel):
    panel.select_table("orders")
    panel.filter_bar.add_condition(FilterCondition("id", FilterOp.GE, 10))
    panel.set_sorts([SortSpec("total", False)])
    panel.table_view.setCurrentIndex(panel.table_view.model().index(1, 1))  # id 1199 -> customer 2
    assert panel.follow_foreign_key(1, 1)
    model = panel.table_view.model()
    assert panel._current_table == "customers" and model.rowCount() == 1
    assert model.index(0, 1).data() == "Bob"
    assert not panel.btn_back.isHidden() and "orders › customers" in panel.breadcrumb_label.text()
    assert panel.go_back()
    assert panel._current_table == "orders" and panel.sort_column == "total"
    assert panel.filter_bar.conditions == [FilterCondition("id", FilterOp.GE, 10)]
    assert panel.table_view.currentIndex().row() == 1
    assert panel.btn_back.isHidden() and not panel.go_back()


def test_history_is_bounded_and_reset_by_a_manual_choice(panel):
    for i in range(25):
        panel._open_search_result("customers" if i % 2 else "orders", None, "id", 1)
    assert len(panel._history) == 20
    panel.select_table("plain")
    assert not panel._history and panel.btn_back.isHidden()


def test_global_search_jump_isolates_the_row(panel, qtbot):
    panel.show_global_search()
    assert panel.view_tabs.currentIndex() == TAB_SEARCH
    search = panel.global_search
    search.query_edit.setText("second")
    search.start_search()
    qtbot.waitUntil(lambda: not search.is_searching, timeout=5000)
    search.tree.itemActivated.emit(search.tree.topLevelItem(0).child(0), 0)
    assert panel.view_tabs.currentIndex() == TAB_DATA and panel._current_table == "plain"
    qtbot.waitUntil(lambda: panel.table_view.model() is not None, timeout=5000)
    assert panel.filter_bar.raw_where == "_rowid_ = 2"
    assert panel.table_view.model().rowCount() == 1
    assert panel.table_view.currentIndex().data() == "second"


def test_missing_foreign_key_target_is_reported(tmp_path, qtbot):
    path = tmp_path / "fk.db"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("""
            CREATE TABLE a (x INTEGER REFERENCES gone(id));
            INSERT INTO a VALUES (1);
            CREATE TABLE parent (p, q, PRIMARY KEY (p, q));
            INSERT INTO parent VALUES (1, 'x'), (1, 'y');
            CREATE TABLE child (p, q, FOREIGN KEY (p, q) REFERENCES PARENT);
            INSERT INTO child VALUES (1, 'y'), (1, NULL);
        """)
    panel = SqlitePanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    assert not panel.follow_foreign_key(0, 0) and "gone" in panel.error_label.text()
    panel.select_table("child")
    assert not panel.follow_foreign_key(1, 0)  # a partly NULL key references nothing
    assert panel.follow_foreign_key(0, 0)
    assert panel._current_table == "parent" and panel.table_view.model().index(0, 1).data() == "y"
    panel.cleanup()


def test_tree_groups_overview_and_schema_objects(panel, qtbot):
    tree = panel.object_tree
    assert [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())] == [
        "Database Overview", "Tables (3)", "Views (1)", "Indexes (1)"]
    orders = tree.item_for("orders")
    assert orders.childCount() == 0
    orders.setExpanded(True)
    texts = [orders.child(i).text(0) for i in range(orders.childCount())]
    assert texts[0] == "id  INTEGER  [PK]" and "[FK → customers]" in texts[1]
    tree.setCurrentItem(tree.topLevelItem(3).child(0))
    assert panel._current_table == "orders" and panel.view_tabs.currentIndex() == TAB_SCHEMA
    tree.setCurrentItem(tree.topLevelItem(0))
    assert panel.page_stack.currentWidget() is panel.overview
    qtbot.waitUntil(lambda: panel.overview.ranked_names()[0] == "orders", timeout=5000)
    panel.overview.bar("customers").click()
    assert panel.page_stack.currentIndex() == 0 and panel._current_table == "customers"
    assert tree.current_object().name == "customers"


def test_filtering_the_tree_keeps_the_open_table(panel):
    panel.select_table("orders")
    panel.filter_edit.setText("cust")
    assert panel.object_tree.table_names() == ["customers"] and panel._current_table == "orders"
    panel.filter_edit.setText("")
    assert panel.object_tree.current_object().name == "orders"


# ---------------------------------------------------------------------------
# Grid, filters, inspector
# ---------------------------------------------------------------------------

def test_shift_click_sorts_by_several_columns(panel):
    panel.select_table("orders")
    panel._on_header_clicked(1, additive=False)
    panel._on_header_clicked(0, additive=True)
    panel._on_header_clicked(0, additive=True)
    header = panel.table_view.model().headerData
    horizontal = Qt.Orientation.Horizontal
    assert (header(1, horizontal), header(0, horizontal)) == ("customer ▲1", "id ▼2")
    assert panel.table_view.model().index(0, 0).data() == "1200"
    panel._on_header_clicked(0, additive=True)
    assert panel._sorts == [SortSpec("customer")]


def test_filter_counts_find_and_export_combine(panel, qtbot, tmp_path):
    panel.select_table("orders")
    panel.filter_bar.add_condition(FilterCondition("customer", FilterOp.EQ, 1))
    qtbot.waitUntil(lambda: "600" in panel.row_count_label.text() and "1200" in panel.row_count_label.text(), timeout=5000)
    panel.search_table_full("note 11")
    qtbot.waitUntil(lambda: not panel.is_searching, timeout=5000)
    rows = panel.table_view.model().rowCount()
    assert 0 < rows < 100
    out = tmp_path / "o.md"
    assert panel.export_current_table("md", str(out)) == rows
    panel.table_view.selectionModel().select(
        panel.table_view.model().index(1, 0), QItemSelectionModel.SelectionFlag.Select)
    # Row 0 is selected too: quick find put the cursor on its first match.
    assert panel.export_selection("csv", str(tmp_path / "s.csv")) == 2


def test_raw_where_loads_in_background_and_opens_in_console(panel, qtbot):
    panel.select_table("orders")
    panel.filter_bar.set_mode("where")
    panel.filter_bar.where_edit.setText("id % 400 = 0")
    assert panel.filter_bar.apply_where_text()
    qtbot.waitUntil(lambda: panel.table_view.model() is not None, timeout=5000)
    assert panel.table_view.model().rowCount() == 3
    panel.set_sorts([SortSpec("id", False)])
    panel.filter_bar.btn_open_sql.click()
    assert panel.view_tabs.currentIndex() == TAB_CONSOLE
    panel.sql_console.execute_current_query()
    qtbot.waitUntil(lambda: panel.sql_console.last_result is not None, timeout=5000)
    assert [r[0] for r in panel.sql_console.last_result.rows] == [1200, 800, 400]


def test_hidden_columns_survive_a_reload_and_are_not_copied(panel, qapp):
    panel.select_table("customers")
    panel.filter_bar.set_column_visible("name", False)
    panel.set_sorts([SortSpec("id", False)])
    assert panel.table_view.isColumnHidden(1)
    panel.table_view.selectAll()
    panel.copy_selection_to_clipboard()
    assert qapp.clipboard().text() == "2\tRome\n1\tOslo"


def test_inspector_follows_selection_and_stages_edits(panel, qtbot):
    unlock(panel)
    panel.show()
    panel.show_inspector(TAB_CELL)
    model = panel.table_view.model()
    panel.table_view.setCurrentIndex(model.index(4, 3))
    drawer = panel.inspector_drawer
    qtbot.waitUntil(lambda: drawer.text_edit.toPlainText() == "note 5", timeout=3000)
    drawer.text_edit.setPlainText("from drawer")
    drawer.btn_apply.click()
    assert model.raw_value(4, 3) == "from drawer"
    panel.discard_changes()
    drawer.tabs.setCurrentIndex(TAB_STATS)
    panel.table_view.setCurrentIndex(model.index(4, 1))
    qtbot.waitUntil(lambda: drawer.stats_widget.stats is not None
                    and drawer.stats_widget.stats.column == "customer", timeout=5000)
    drawer.stats_widget.bars()[0].click()
    assert panel.filter_bar.conditions[0].column == "customer"


def test_console_rows_reach_the_inspector(panel, qtbot):
    panel.show()
    panel.show_inspector(TAB_CELL)
    panel.show_workspace(TAB_CONSOLE)
    panel.sql_console.execute_query("SELECT 'from console' AS c")
    qtbot.waitUntil(lambda: panel.sql_console.last_result is not None, timeout=5000)
    view = panel.sql_console.result_view
    view.setCurrentIndex(view.model().index(0, 0))
    assert panel.inspector_drawer.text_edit.toPlainText() == "from console"
    assert panel.inspector_drawer.edit_controls.isHidden()


def test_selection_summary(panel, qtbot):
    panel.select_table("orders")
    model = panel.table_view.model()
    for row in range(3):
        panel.table_view.selectionModel().select(model.index(row, 2), QItemSelectionModel.SelectionFlag.Select)
    qtbot.waitUntil(lambda: "9" in panel.selection_label.text(), timeout=3000)
    assert "3" in panel.selection_label.text()


def test_cell_menu_filters(panel):
    panel.select_table("customers")
    menu = panel.build_cell_menu(panel.table_view.model().index(1, 2))
    action = next(a for a in menu.actions() if a.text() == "Exclude This Value")
    action.trigger()
    assert panel.filter_bar.conditions == [FilterCondition("city", FilterOp.NE, "Rome")]
    assert panel.table_view.model().rowCount() == 1


def test_export_with_staged_edits_asks_first(panel, monkeypatch):
    unlock(panel)
    stage(panel)
    monkeypatch.setattr(panel_module, "confirm_export_without_changes", lambda _p: False)
    monkeypatch.setattr(panel_module.QFileDialog, "getSaveFileName", lambda *_: pytest.fail("must not export"))
    panel._export_table_dialog("csv")


# ---------------------------------------------------------------------------
# Quick View
# ---------------------------------------------------------------------------

def test_quick_view_is_compact_and_read_only(db, qtbot):
    quick = QuickViewContainer()
    qtbot.addWidget(quick)
    quick.show()
    quick.load_file(db)
    panel = quick._current_viewer_panel
    assert isinstance(panel, SqlitePanel)
    assert panel.btn_edit.isHidden() and not panel.btn_edit.isEnabled()
    assert panel.inspector_drawer.isHidden()
    assert panel._eligibility.block is EditBlock.COMPACT
    panel.select_table("orders")
    panel._edit_unlocked = True
    panel._refresh_eligibility()
    assert not panel.table_view.model().editing_enabled
    quick.cleanup()


def test_double_click_targets(panel, qtbot, monkeypatch):
    opened = []
    monkeypatch.setattr(panel_module.CellBlobInspectorDialog, "exec", lambda dialog: opened.append(dialog))
    panel.select_table("customers")
    panel.show()
    view = panel.table_view

    def double_click(row, col):
        point: QPoint = view.visualRect(view.model().index(row, col)).center()
        qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=point)
        qtbot.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=point)

    double_click(0, 1)
    assert len(opened) == 1
    panel.btn_edit.setChecked(True)
    double_click(0, 1)
    assert len(opened) == 1 and view.findChild(QLineEdit) is not None
