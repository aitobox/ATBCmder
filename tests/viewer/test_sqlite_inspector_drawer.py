"""SQLite inspector drawer (#490): row form, cell view and editing, timestamps, column statistics."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QToolButton

from atbcmder.ui.universal_viewer import sqlite_inspector_drawer as drawer_module
from atbcmder.ui.universal_viewer.sqlite_column_stats import ColumnStatsRunnable, ColumnStatsWidget
from atbcmder.ui.universal_viewer.sqlite_inspector import (
    ForeignKeyInfo,
    SchemaExplorerWidget,
    TableSchema,
    TimestampDecoder,
)
from atbcmder.ui.universal_viewer.sqlite_inspector_drawer import (
    TAB_CELL,
    TAB_ROW,
    TAB_STATS,
    RowCellInspectorDrawer,
)
from atbcmder.ui.universal_viewer.sqlite_model import SqliteTableModel, format_cell_value
from atbcmder.ui.universal_viewer.sqlite_query_builder import FilterCondition, FilterOp
from atbcmder.ui.universal_viewer.sqlite_readonly import ColumnMeta
from atbcmder.ui.universal_viewer.sqlite_writer import RowKey


def png_bytes() -> bytes:
    image = QImage(8, 6, QImage.Format.Format_RGB32)
    image.fill(0)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


COLUMNS = [
    ColumnMeta("id", "INTEGER", pk=1), ColumnMeta("ref", "INTEGER"), ColumnMeta("doc", "TEXT"),
    ColumnMeta("pic", "BLOB"), ColumnMeta("at", "INTEGER"), ColumnMeta("r", "REAL"),
]


@pytest.fixture
def setup(qtbot):
    rows = [
        (1, 7, '{"a": [1, {"b": null}]}', png_bytes(), 1_700_000_000, 1.5),
        (2, None, "plain", None, 5, None),
    ]
    model = SqliteTableModel(
        iter([[format_cell_value(c) for c in r] for r in rows]), list(rows),
        headers=[c.name for c in COLUMNS], table="t", columns=COLUMNS,
        row_keys=[RowKey(("id",), (r[0],)) for r in rows], foreign_keys={"ref": "other"})
    drawer = RowCellInspectorDrawer()
    qtbot.addWidget(drawer)
    drawer.resize(420, 600)
    drawer.show()

    def stage(row, col, value):
        model.stage_edit(row, col, value)
        drawer.show_model_cell(model, row, col, {"ref": "other"})

    drawer.edit_requested.connect(stage)

    def show(row, col, tab):
        drawer.tabs.setCurrentIndex(tab)
        drawer.show_model_cell(model, row, col, {"ref": "other"})
        return drawer

    return model, show


# -- timestamps -------------------------------------------------------------

@pytest.mark.parametrize("value, ms", [
    (1_000_000_000, False), (4_102_444_800, False), (1_000_000_000_000, True),
    (4_102_444_800_000, True), (1_700_000_000.5, False), ("1700000000", False),
])
def test_plausible_timestamps(value, ms):
    decoded = TimestampDecoder.decode(value)
    assert decoded is not None and decoded.milliseconds is ms
    seconds = float(value) / (1000 if ms else 1)
    for text in (decoded.utc, decoded.local):
        assert abs(datetime.fromisoformat(text).timestamp() - seconds) < 1


@pytest.mark.parametrize("value", [
    999_999_999, 4_102_444_801, 999_999_999_999, 4_102_444_800_001, None, True, "abc", b"1700000000", float("nan"),
])
def test_other_values_are_not_timestamps(value):
    assert TimestampDecoder.decode(value) is None


# -- row form ---------------------------------------------------------------

def test_row_form_badges_and_fk_jump(setup, qtbot):
    _, show = setup
    drawer = show(0, 1, TAB_ROW)
    form = drawer.row_form
    assert [form.item(r, 0).text() for r in range(3)] == ["id  [PK]", "ref  [FK]", "doc"]
    assert form.item(4, 1).text() == "1700000000"
    button = form.cellWidget(1, 2)
    assert isinstance(button, QToolButton)
    with qtbot.waitSignal(drawer.fk_requested) as got:
        button.click()
    assert got.args == [0, 1]
    assert drawer.btn_form_null.isHidden()
    show(1, 0, TAB_ROW)
    assert form.cellWidget(1, 2) is None  # NULL references nothing


def test_row_form_edits_only_when_unlocked(setup):
    model, show = setup
    drawer = show(0, 1, TAB_ROW)
    editable = Qt.ItemFlag.ItemIsEditable
    assert not drawer.row_form.item(2, 1).flags() & editable
    model.set_editing_enabled(True)
    show(0, 1, TAB_ROW)
    assert [bool(drawer.row_form.item(r, 1).flags() & editable) for r in range(6)] == [
        False, True, True, False, True, True]
    drawer.row_form.item(1, 1).setText("8")
    assert model.raw_value(0, 1) == 8
    drawer.row_form.setCurrentCell(2, 1)
    drawer.btn_form_null.click()
    assert model.raw_value(0, 2) is None
    assert len(model.staged_edits) == 2


# -- cell -------------------------------------------------------------------

def test_cell_views_follow_the_value(setup):
    _, show = setup
    drawer = show(0, 2, TAB_CELL)
    views = drawer.views
    assert views.currentIndex() == 1 and '"a": [' in drawer.json_edit.toPlainText()
    drawer.tree_check.setChecked(True)
    top = drawer.json_tree.topLevelItem(0)
    assert top.text(0) == "a" and top.child(1).child(0).text(1) == "null"
    assert not views.isTabVisible(2) and not views.isTabVisible(3)
    assert drawer.edit_controls.isHidden() and drawer.text_edit.isReadOnly()

    show(0, 3, TAB_CELL)
    assert views.currentIndex() == 2 and not views.isTabVisible(1)
    assert "PNG" in drawer.cell_label.text() and not drawer.image_label.pixmap().isNull()
    views.setCurrentIndex(3)
    assert "89 50 4E 47" in drawer.hex_edit.toPlainText()

    show(0, 4, TAB_CELL)
    assert not drawer.timestamp_label.isHidden() and "2023-11-14T22:13:20Z" in drawer.timestamp_label.text()
    show(1, 2, TAB_CELL)
    assert drawer.timestamp_label.isHidden() and "5" in drawer.size_label.text()


def test_apply_edit_with_type_selector(setup):
    model, show = setup
    model.set_editing_enabled(True)
    drawer = show(0, 4, TAB_CELL)
    assert drawer.type_combo.currentText() == "INTEGER"
    drawer.text_edit.setPlainText("12x")
    assert not drawer.btn_apply.isEnabled() and not drawer.validation_label.isHidden()
    drawer.text_edit.setPlainText("12")
    drawer.btn_apply.click()
    assert model.raw_value(0, 4) == 12
    drawer.type_combo.setCurrentText("REAL")
    drawer.btn_apply.click()
    assert isinstance(model.raw_value(0, 4), float)
    drawer.type_combo.setCurrentText("TEXT")
    drawer.btn_apply.click()
    assert model.raw_value(0, 4) == "12.0"
    drawer.btn_set_null.click()
    assert model.raw_value(0, 4) is None and not drawer.btn_set_null.isEnabled()


@pytest.mark.parametrize("stored, typed, expected", [
    ("a\r\nb", "a\nb\nc", "a\r\nb\r\nc"), ("a\nb", "a\nc", "a\nc"),
])
def test_line_breaks_survive_an_edit(setup, stored, typed, expected):
    model, show = setup
    model.set_editing_enabled(True)
    model._raw_rows[1] = (*model._raw_rows[1][:2], stored, *model._raw_rows[1][3:])
    drawer = show(1, 2, TAB_CELL)
    drawer.apply_edit()
    assert not model.has_staged_edits  # nothing typed, nothing changed
    drawer.text_edit.setPlainText(typed)
    drawer.btn_apply.click()
    assert model.raw_value(1, 2) == expected


@pytest.mark.parametrize("stored", ["a\r\nb\nc", "a\rb", "a\u2029b"])
def test_text_the_editor_would_alter_stays_read_only(setup, stored):
    model, show = setup
    model.set_editing_enabled(True)
    model._raw_rows[1] = (*model._raw_rows[1][:2], stored, *model._raw_rows[1][3:])
    drawer = show(1, 2, TAB_CELL)
    assert drawer.text_edit.isReadOnly() and not drawer.btn_apply.isEnabled()


def test_json_is_checked_while_typing_but_still_allowed(setup):
    model, show = setup
    model.set_editing_enabled(True)
    drawer = show(0, 2, TAB_CELL)
    assert drawer.views.currentIndex() == 0  # editing starts on the editable text
    drawer.text_edit.setPlainText('{"a": }')
    assert not drawer.validation_label.isHidden() and drawer.btn_apply.isEnabled()
    drawer.text_edit.setPlainText('{"a": 1}')
    assert drawer.validation_label.isHidden()


def test_replace_and_save_blob(setup, tmp_path: Path, monkeypatch):
    model, show = setup
    model.set_editing_enabled(True)
    drawer = show(1, 3, TAB_CELL)
    source = tmp_path / "in.bin"
    source.write_bytes(b"\x00" * 64)
    assert drawer.replace_blob_from(str(source))
    assert model.raw_value(1, 3) == b"\x00" * 64
    assert drawer.text_edit.isReadOnly()
    out = tmp_path / "out.bin"
    assert drawer.save_value_to(str(out)) and out.read_bytes() == b"\x00" * 64
    monkeypatch.setattr(drawer_module, "MAX_REPLACE_BLOB_BYTES", 63)
    assert not drawer.replace_blob_from(str(source))
    assert not drawer.replace_blob_from(str(tmp_path / "missing"))
    assert not drawer.validation_label.isHidden()


def test_clipped_text_cannot_be_applied(setup, monkeypatch):
    model, show = setup
    model.set_editing_enabled(True)
    monkeypatch.setattr(drawer_module, "MAX_TEXT_CHARS", 3)
    drawer = show(1, 2, TAB_CELL)
    assert drawer.text_edit.toPlainText() == "pla" and drawer.text_edit.isReadOnly()
    drawer.apply_edit()
    assert not model.has_staged_edits


def test_copy_pop_out_and_console_rows(setup, qtbot):
    _, show = setup
    drawer = show(1, 2, TAB_CELL)
    drawer.copy_value()
    assert QApplication.clipboard().text() == "plain"
    with qtbot.waitSignal(drawer.pop_out_requested) as got:
        drawer.btn_pop_out.click()
    assert got.args == ["doc", "plain"]
    drawer.show_result_cell(["x", "x"], [1, None], 1)
    assert "NULL" in drawer.cell_label.text() and drawer.edit_controls.isHidden()
    drawer.clear()
    assert not drawer.btn_copy.isEnabled()


# -- statistics -------------------------------------------------------------

@pytest.fixture
def stats_db(tmp_path: Path) -> str:
    path = str(tmp_path / "stats.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (g INTEGER, v)")
    conn.executemany("INSERT INTO t VALUES (?, ?)", [
        (1, 10), (1, 10), (1, 2.5), (1, None), (2, "text"), (2, 2 ** 63 - 1), (2, 2 ** 63 - 1)])
    conn.commit()
    conn.close()
    return path


def compute(qtbot, widget: ColumnStatsWidget, job: ColumnStatsRunnable):
    widget.start(job)
    qtbot.waitUntil(lambda: not widget.is_running, timeout=5000)
    return widget.stats


def test_statistics_respect_filters(qtbot, stats_db):
    widget = ColumnStatsWidget()
    qtbot.addWidget(widget)
    stats = compute(qtbot, widget, ColumnStatsRunnable(
        stats_db, "t", "v", [FilterCondition("g", FilterOp.EQ, 1)]))
    assert (stats.total, stats.non_null, stats.distinct, stats.null_percent) == (4, 3, 2, 25.0)
    assert (stats.minimum, stats.maximum, stats.average, stats.sum) == (2.5, 10, 7.5, 22.5)
    assert stats.top[0] == (10, 2)
    with qtbot.waitSignal(widget.filter_requested) as got:
        widget.bars()[0].click()
    assert got.args == [FilterCondition("v", FilterOp.EQ, 10)]
    everything = compute(qtbot, widget, ColumnStatsRunnable(stats_db, "t", "v"))
    assert everything.sum > 2 ** 63  # a plain sum() would overflow
    null_bar = next(b for b, (v, _) in zip(widget.bars(), everything.top, strict=True) if v is None)
    with qtbot.waitSignal(widget.filter_requested) as got:
        null_bar.click()
    assert got.args[0].op is FilterOp.IS_NULL


def test_statistics_report_errors_and_cancel(qtbot, stats_db):
    widget = ColumnStatsWidget()
    qtbot.addWidget(widget)
    assert compute(qtbot, widget, ColumnStatsRunnable(stats_db, "t", "v", raw_where="nope = 1")) is None
    assert "nope" in widget.status_label.text()
    slow = ColumnStatsRunnable(stats_db, "t", "v", raw_where=(
        "(WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 1000000000) "
        "SELECT sum(x) FROM c) > g"))
    widget.start(slow)
    widget.clear()
    assert slow.cancelled and not widget.is_running
    from PySide6.QtCore import QThreadPool
    assert QThreadPool.globalInstance().waitForDone(5000)


def test_drawer_computes_statistics_only_when_shown(setup, qtbot, stats_db):
    _, show = setup
    asked = []

    def factory(column):
        asked.append(column)
        return ColumnStatsRunnable(stats_db, "t", "v")

    drawer = show(0, 1, TAB_ROW)
    drawer.stats_job_factory = factory
    assert asked == []
    show(0, 1, TAB_STATS)
    show(1, 1, TAB_STATS)  # same column: keep the result
    assert asked == ["ref"]
    drawer.invalidate_stats()
    show(1, 1, TAB_STATS)
    assert asked == ["ref", "ref"]
    qtbot.waitUntil(lambda: drawer.stats_widget.stats is not None, timeout=5000)
    drawer.cleanup()


def test_schema_explorer_opens_the_referenced_table(qtbot):
    explorer = SchemaExplorerWidget()
    qtbot.addWidget(explorer)
    explorer.set_schema(TableSchema("t", foreign_keys=[ForeignKeyInfo(0, "a", "other", "id", "", "")]))
    with qtbot.waitSignal(explorer.table_requested) as got:
        explorer.fks_table.cellDoubleClicked.emit(0, 1)
    assert got.args == ["other"]
