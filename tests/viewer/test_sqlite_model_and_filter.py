"""SQLite data grid (#489): staged edits, typed cells, selection summary, and the filter bar."""
from __future__ import annotations

import sqlite3

import pytest
from PySide6.QtCore import QItemSelection, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QLineEdit, QStyleOptionViewItem, QTableView

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.universal_viewer.sqlite_filter_bar import MODE_VISUAL, MODE_WHERE, SqliteFilterBar
from atbcmder.ui.universal_viewer.sqlite_model import (
    BlobBadgeRole,
    CellKindRole,
    DirtyRole,
    ForeignKeyRole,
    SqliteCellDelegate,
    SqliteTableModel,
    blob_format,
    format_cell_value,
    parse_scalar_text,
)
from atbcmder.ui.universal_viewer.sqlite_query_builder import FilterCondition, FilterOp, SortSpec, validate_where
from atbcmder.ui.universal_viewer.sqlite_readonly import ColumnMeta
from atbcmder.ui.universal_viewer.sqlite_writer import RowKey

COLUMNS = [
    ColumnMeta("id", "INTEGER", pk=1),
    ColumnMeta("name", "TEXT"),
    ColumnMeta("n", "INTEGER"),
    ColumnMeta("r", "REAL"),
    ColumnMeta("b", "BLOB"),
    ColumnMeta("gen", "INTEGER", hidden=2),
]
ROWS = [
    (1, "one", 10, 1.5, b"\x89PNG\r\n\x1a\n" + b"0" * 2000, 11),
    (2, None, None, None, None, None),
    (3, "three", 30, 2.5, b"x", 31),
]
DISPLAY = Qt.ItemDataRole.DisplayRole


def make_model(rows=ROWS, **kwargs) -> SqliteTableModel:
    raw = [tuple(r) for r in rows]
    options = {
        "headers": [c.name for c in COLUMNS],
        "table": "t",
        "row_keys": [RowKey(("id",), (r[0],)) for r in rows],
        "columns": COLUMNS,
        "foreign_keys": {"n": "other"},
    }
    options.update(kwargs)
    return SqliteTableModel(iter([[format_cell_value(c) for c in r] for r in rows]), raw, **options)


@pytest.fixture
def model(qapp):
    instance = make_model()
    instance.set_editing_enabled(True)
    return instance


def test_display_and_kind_roles(model):
    assert model.index(1, 1).data() == "NULL"
    assert model.index(2, 4).data() == "<BLOB: 1 B>"
    assert [model.index(0, c).data(CellKindRole) for c in range(5)] == ["number", "text", "number", "number", "blob"]
    assert model.index(1, 1).data(CellKindRole) == "null"
    assert model.index(0, 4).data(BlobBadgeRole).startswith("PNG · 2.0 KB")
    assert model.index(0, 2).data(ForeignKeyRole) == "other"
    assert model.index(1, 2).data(ForeignKeyRole) is None  # NULL references nothing
    align = Qt.ItemDataRole.TextAlignmentRole
    assert model.index(0, 2).data(align) & Qt.AlignmentFlag.AlignRight
    assert model.index(0, 1).data(align) & Qt.AlignmentFlag.AlignLeft


@pytest.mark.parametrize("data, name", [
    (b"\xff\xd8\xff\xe0", "JPEG"), (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "WEBP"), (b"GIF89a", "GIF"),
    (b"%PDF-1.7", "PDF"), (b"PK\x03\x04", "ZIP"), (b"\x1f\x8b\x08", "GZIP"), (b"RIFF", "BLOB"), (b"", "BLOB"),
])
def test_blob_format(data, name):
    assert blob_format(data) == name


def test_locked_columns_and_read_only_state(model):
    editable = [bool(model.flags(model.index(0, c)) & Qt.ItemFlag.ItemIsEditable) for c in range(6)]
    assert editable == [False, True, True, True, False, False]  # BLOBs are replaced in the inspector
    assert not model.stage_edit(0, 0, 9)
    assert not model.stage_edit(0, 5, 9)
    model.set_editing_enabled(False)
    assert not model.setData(model.index(0, 1), "x")
    assert not model.has_staged_edits


def test_rows_without_keys_or_with_duplicate_names_cannot_be_edited(qapp):
    no_keys = make_model(row_keys=None)
    no_keys.set_editing_enabled(True)
    assert not no_keys.stage_edit(0, 1, "x")
    duplicated = make_model(headers=["id", "name", "name", "r", "b", "gen"])
    duplicated.set_editing_enabled(True)
    assert not duplicated.stage_edit(0, 1, "x")


def test_stage_revert_and_undo(model):
    changes = []
    model.staged_changed.connect(lambda: changes.append(len(model.staged_edits)))
    cell = model.index(0, 1)
    assert model.setData(cell, "two")
    assert model.setData(cell, "three")
    assert cell.data() == "three" and cell.data(DirtyRole)
    edit = model.staged_edits[0]
    assert (edit.table, edit.col_name, edit.original_value, edit.new_value) == ("t", "name", "one", "three")
    assert model.original_value(0, 1) == "one"
    assert model.setData(cell, "one")  # back to the stored value drops the edit
    assert not model.has_staged_edits and not cell.data(DirtyRole)
    assert model.undo() and cell.data() == "three"
    assert model.undo() and cell.data() == "two"
    assert model.undo() and cell.data() == "one"
    assert not model.undo()
    assert changes == [1, 1, 0, 1, 1, 0]


def test_revert_needs_the_exact_type(model):
    assert model.stage_edit(0, 2, 10.0)  # REAL 10.0 is a change from INTEGER 10
    assert model.has_staged_edits
    assert model.stage_edit(0, 2, 10)
    assert not model.has_staged_edits


def test_discard(model):
    model.stage_edit(0, 1, None)
    model.stage_edit(2, 4, b"new")
    assert model.index(0, 1).data() == "NULL" and model.raw_value(2, 4) == b"new"
    model.discard_staged()
    assert model.raw_value(0, 1) == "one" and not model.can_undo


@pytest.mark.parametrize("text, original, col_type, expected", [
    ("NULL", "a", "TEXT", "NULL"),
    ("42", "a", "TEXT", "42"),
    ("42", 1, "INTEGER", 42),
    ("4.5", 1, "INTEGER", 4.5),
    ("abc", 1, "INTEGER", "abc"),
    ("2", 1.5, "REAL", 2.0),
    ("7", None, "INTEGER", 7),
    ("7", None, "TEXT", "7"),
    ("NULL", None, "INTEGER", "NULL"),
])
def test_inline_text_keeps_the_cell_type(text, original, col_type, expected):
    value = parse_scalar_text(text, original, col_type)
    assert type(value) is type(expected) and value == expected


@pytest.mark.parametrize("value, fits", [
    ("one line", True), (5, True), (None, True), ("a\nb", False), ("a\r", False), ("a\u2028b", False),
    ("x" * 40_000, False), (b"x", False),
])
def test_only_values_a_line_editor_keeps_are_edited_inline(qapp, value, fits):
    instance = make_model([(1, value, 1, 1.0, None, 1)])
    instance.set_editing_enabled(True)
    assert bool(instance.flags(instance.index(0, 1)) & Qt.ItemFlag.ItemIsEditable) is fits


def test_selection_summary_uses_staged_values(model):
    model.stage_edit(0, 2, 20)
    got = model.selection_summary(QItemSelection(model.index(0, 1), model.index(2, 2)))
    assert (got.count, got.numeric_count, got.sum, got.avg) == (6, 2, 50, 25)
    assert model.selection_summary(QItemSelection()).avg is None


def test_sort_badges(model):
    def header(col):
        return model.headerData(col, Qt.Orientation.Horizontal)
    assert header(1) == "name"
    model.set_sorts([SortSpec("name")])
    assert header(1) == "name ▲"
    model.set_sorts([SortSpec("name"), SortSpec("n", False)])
    assert (header(1), header(2)) == ("name ▲1", "n ▼2")


def test_delegate_editor_leaves_an_untouched_null_alone(model, qtbot):
    view = QTableView()
    qtbot.addWidget(view)
    view.setModel(model)
    delegate = SqliteCellDelegate(view)
    index = model.index(1, 1)
    editor = delegate.createEditor(view.viewport(), QStyleOptionViewItem(), index)
    assert isinstance(editor, QLineEdit)
    delegate.setEditorData(editor, index)
    delegate.setModelData(editor, model, index)
    assert not model.has_staged_edits
    qtbot.keyClicks(editor, "hi")
    delegate.setModelData(editor, model, index)
    assert model.raw_value(1, 1) == "hi"


def test_delegate_paints_dirty_cells_with_theme_tokens(model, qtbot):
    view = QTableView()
    qtbot.addWidget(view)
    view.setModel(model)
    view.setItemDelegate(SqliteCellDelegate(view))
    view.resize(700, 200)

    def colors() -> set[int]:
        image: QImage = view.viewport().grab(view.visualRect(model.index(0, 1))).toImage()
        return {image.pixel(x, y) for x in range(0, image.width(), 4) for y in range(0, image.height(), 4)}

    marked = QColor(ThemeManager.instance().tokens().marked).rgb()
    assert marked not in colors()
    model.stage_edit(0, 1, "changed")
    assert marked in colors()


# ---------------------------------------------------------------------------
# Filter bar
# ---------------------------------------------------------------------------

@pytest.fixture
def bar(qtbot):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT, n INTEGER)")
    widget = SqliteFilterBar()
    qtbot.addWidget(widget)
    widget.validator = lambda expression: validate_where(conn, "t", expression)
    widget.set_table([ColumnMeta("id", "INTEGER", pk=1), ColumnMeta("name", "TEXT"), ColumnMeta("n", "INTEGER")])
    widget.emitted = []
    widget.filters_changed.connect(lambda: widget.emitted.append((widget.conditions, widget.raw_where)))
    yield widget
    conn.close()


def fill(bar: SqliteFilterBar, column: str, op: FilterOp, value: str = "") -> bool:
    bar.column_combo.setCurrentIndex(bar.column_combo.findData(column))
    bar.op_combo.setCurrentIndex(list(FilterOp).index(op))
    bar.value_edit.setText(value)
    return bar.add_from_fields()


def test_chips_are_typed_added_and_removed(bar):
    assert fill(bar, "n", FilterOp.GE, "5")
    assert fill(bar, "name", FilterOp.EQ, "5")
    assert fill(bar, "name", FilterOp.IS_NULL, "ignored")
    assert not fill(bar, "name", FilterOp.CONTAINS, "")
    assert bar.conditions == [
        FilterCondition("n", FilterOp.GE, 5),
        FilterCondition("name", FilterOp.EQ, "5"),
        FilterCondition("name", FilterOp.IS_NULL),
    ]
    assert len(bar.chip_texts()) == 3 and len(bar.emitted) == 3
    assert bar.remove_condition(0)
    assert [c.column for c in bar.conditions] == ["name", "name"]
    assert bar.clear_filters() and not bar.is_active
    assert len(bar.emitted) == 5


def test_switching_modes_carries_chips_over_and_back(bar):
    fill(bar, "n", FilterOp.GT, "5")
    bar.emitted.clear()
    bar.set_mode(MODE_WHERE)
    assert bar.where_edit.text() == bar.raw_where == '"n" > 5'
    assert bar.conditions == []
    bar.set_mode(MODE_VISUAL)  # untouched: same rows, no reload, no note
    assert bar.emitted == [] and bar.message_label.isHidden()

    bar.set_mode(MODE_WHERE)
    bar.where_edit.setText("id < 3")
    assert bar.apply_where_text()
    bar.set_mode(MODE_VISUAL)
    assert bar.conditions == [FilterCondition("n", FilterOp.GT, 5)]
    assert "id < 3" in bar.message_label.text() and not bar.message_label.isHidden()
    assert len(bar.emitted) == 2


def test_invalid_where_shows_an_error_and_keeps_the_filter(bar):
    bar.set_mode(MODE_WHERE)
    bar.where_edit.setText("id > 1")
    assert bar.apply_where_text()
    for bad in ("nope = 1", "1) OR (1", "id >"):
        bar.where_edit.setText(bad)
        assert not bar.apply_where_text()
        assert not bar.message_label.isHidden()
    assert bar.raw_where == "id > 1" and len(bar.emitted) == 1


def test_guard_can_refuse_every_change(bar):
    fill(bar, "n", FilterOp.GT, "5")
    before = bar.conditions
    bar.change_guard = lambda: False
    assert not fill(bar, "n", FilterOp.LT, "9")
    assert not bar.remove_condition(0)
    assert not bar.clear_filters()
    assert bar.conditions == before and len(bar.emitted) == 1
    bar.change_guard = lambda: True
    bar.set_mode(MODE_WHERE)
    bar.where_edit.setText("id = 1")
    bar.apply_where_text()
    bar.change_guard = lambda: False
    bar.btn_visual.click()
    assert bar.mode == MODE_WHERE and bar.btn_where.isChecked() and bar.raw_where == "id = 1"


def test_column_checklist(bar):
    seen = []
    bar.hidden_columns_changed.connect(seen.append)
    actions = bar.columns_menu.actions()[2:]
    actions[1].trigger()
    assert seen[-1] == {"name"}
    actions[0].trigger()
    actions[2].trigger()  # the last visible column stays
    assert bar.hidden_columns == {"id", "name"} and actions[2].isChecked()
    bar.reset_columns()
    assert seen[-1] == set() and all(a.isChecked() for a in actions)


def test_new_table_resets_the_bar_silently(bar):
    fill(bar, "n", FilterOp.GT, "5")
    bar.emitted.clear()
    bar.set_table([ColumnMeta("x")])
    assert not bar.is_active and bar.emitted == [] and bar.column_combo.count() == 1
