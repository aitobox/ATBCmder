"""Table of lists of objects, filter expressions, large JSONL files and parse error positions."""
from __future__ import annotations

import io
import json
import random
from array import array
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer import data_panel, data_records
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.data_query import QueryError, is_query, parse_query
from atbcmder.ui.universal_viewer.data_records import LineRecords, index_lines
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file

SHOP = {
    "max": 10,
    "a b": {"c": 1},
    "items": [
        {"name": "pen", "price": 5, "tags": ["x"]},
        {"name": "book", "price": 20, "ok": True},
        {"price": "n/a"},
    ],
}


def open_data(qtbot: QtBot, path: Path, content: Any) -> DataPanel:
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 500)
    panel.show()
    panel.load(str(path))
    settle(qtbot, panel)
    return panel


def settle(qtbot: QtBot, panel: DataPanel) -> None:
    qtbot.waitUntil(lambda: not panel.is_busy, timeout=10_000)


def column(panel: DataPanel, number: int) -> list[str]:
    return [panel.table.cell(row, number) for row in range(panel.table.shown_rows)]


# -- expressions --------------------------------------------------------------


@pytest.mark.parametrize(("expression", "values"), [
    ("$.items[*].name", ["pen", "book"]),
    ("$..price", [5, 20, "n/a"]),
    ("$.items[?(@.price < $.max)].name", ["pen"]),
    (".items[] | select(.price > 10 and .ok) | .name", ["book"]),
    ("$['a b'].c", [1]),
    ('."a b".c', [1]),
    ("$.items[-1].price", ["n/a"]),
    ("$.items[0:2].price", [5, 20]),
    ('.items[] | select(.name =~ "^b" or .price == 5) | .name', ["pen", "book"]),
    (".items[] | select(not .name) | .price", ["n/a"]),
    (".items[].tags[]", ["x"]),
    ("$.missing[3]", []),
])
def test_expression_results(expression: str, values: list[Any]) -> None:
    assert [value for _path, value in parse_query(expression).run(SHOP)] == values


@pytest.mark.parametrize(("expression", "paths"), [
    (".price < 10", [(0,)]),
    ("$[?(@.price >= 5)].name", [(0, "name"), (1, "name")]),
    ("$[-1]", [(2,)]),
    ("$[1:]", [(1,), (2,)]),
    ("$..tags[0]", [(0, "tags", 0)]),
    (".name", [(0, "name"), (1, "name")]),
    ("$", [(0,), (1,), (2,)]),
    ("$.name", []),
])
def test_expressions_on_a_list_run_record_by_record(expression: str, paths: list[tuple[Any, ...]]) -> None:
    assert [path for path, _value in parse_query(expression).run(SHOP["items"])] == paths


@pytest.mark.parametrize(("expression", "position"), [
    (".items[", 8), ("$.a.", 5), ("$[1", 4), ("select(.a", 10), (".a <", 5), (".a ]", 4), (".name =~ '('", 10),
])
def test_syntax_error_position(expression: str, position: int) -> None:
    with pytest.raises(QueryError) as caught:
        parse_query(expression)
    assert caught.value.position == position


def test_words_are_not_taken_for_expressions() -> None:
    assert not any(map(is_query, ["$100", ".5", "hello", "a.b", "server.port"]))
    assert all(map(is_query, ["$.a", "$", ".a", "[0]", "select(.a)", "(.a or .b)"]))


# -- records of a file --------------------------------------------------------


def test_line_index_agrees_with_splitting_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data_records.time, "sleep", lambda _seconds: None)
    pick = random.Random(7)
    for _round in range(300):
        monkeypatch.setattr(data_records, "CHUNK_BYTES", pick.randint(1, 30))
        pieces = [b"1", b"22", b"\n", b"\r\n", b"3333333"]
        data = pick.choice([b"", b"\xef\xbb\xbf"]) + b"".join(pick.choice(pieces) for _ in range(pick.randint(0, 40)))
        published: list[int] = []
        starts = index_lines(io.BytesIO(data), lambda: None, published.extend)
        assert list(starts[:-1]) == published and starts[-1] == len(data)
        records = LineRecords(lambda content=data: io.BytesIO(content))
        records.extend(array("Q", starts[:-1]))
        records.finish(starts[-1])
        lines = [line for line in data.removeprefix(b"\xef\xbb\xbf").split(b"\n") if line.strip()]
        assert [record for _row, record in records.walk(None, lambda: None)] == [int(line) for line in lines]


@pytest.fixture
def big_jsonl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(data_panel, "INDEX_THRESHOLD", 1000)
    path = tmp_path / "events.jsonl"
    lines = [json.dumps({"id": n, "level": ["info", "error"][n % 2], "msg": f"Größe {n}"}) for n in range(5000)]
    lines[3] = "{broken"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def open_big(qtbot: QtBot, path: Path) -> DataPanel:
    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 500)
    panel.show()
    panel.load(str(path))
    settle(qtbot, panel)
    return panel


def test_large_jsonl_opens_as_a_table(qtbot: QtBot, big_jsonl: Path) -> None:
    panel = open_big(qtbot, big_jsonl)
    assert panel.is_table_view and panel.table.columns == ["id", "level", "msg"]
    assert panel.table.shown_rows == 5000
    assert panel.table.cell(3, 0) == "{broken"  # one bad line does not hide the others
    assert not panel.btn_toggle_view.isEnabled()

    panel.table.scrollToBottom()
    qtbot.waitUntil(lambda: panel.table.cell(4999, 2) == "Größe 4999", timeout=5000)
    panel.cleanup()


def test_large_jsonl_filters_and_sorts(qtbot: QtBot, big_jsonl: Path) -> None:
    panel = open_big(qtbot, big_jsonl)
    panel.filter_edit.setText("größe 49")  # the file holds escaped characters
    settle(qtbot, panel)
    assert panel.table.shown_rows == 111 and panel.filter_count_label.text().startswith("111")

    panel.filter_edit.setText('.level == "error" and .id > 4990')
    settle(qtbot, panel)
    panel.table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.DescendingOrder)
    settle(qtbot, panel)
    qtbot.waitUntil(lambda: column(panel, 0) == ["4999", "4997", "4995", "4993", "4991"], timeout=5000)

    panel.filter_edit.setText(".msg")
    settle(qtbot, panel)
    assert panel.table.shown_rows == 4999
    panel.filter_edit.clear()
    settle(qtbot, panel)
    assert panel.table.shown_rows == 5000 and panel.table.columns == ["id", "level", "msg"]
    panel.cleanup()


def test_a_record_of_a_large_file_opens_as_a_tree(qtbot: QtBot, big_jsonl: Path) -> None:
    panel = open_big(qtbot, big_jsonl)
    panel.table.record_opened.emit(5)
    assert not panel.is_table_view
    item = panel.tree.topLevelItem(0)
    assert panel.get_item_jsonpath(item.child(0)) == "$[5].id"
    assert json.loads(panel.get_item_subtree_text(item)) == {"id": 5, "level": "error", "msg": "Größe 5"}
    panel.toggle_table_view(True)
    assert panel.is_table_view and panel.table.shown_rows == 5000
    panel.cleanup()


def test_jsonl_has_no_size_limit(tmp_path: Path) -> None:
    path = tmp_path / "sparse.jsonl"
    with open(path, "wb") as stream:
        stream.truncate(60 * 1024 * 1024)
    assert panel_class_for_file(str(path)) is DataPanel


# -- table of a document in memory --------------------------------------------


def test_tree_and_table_switch(qtbot: QtBot, tmp_path: Path) -> None:
    panel = open_data(qtbot, tmp_path / "shop.json", SHOP)
    assert panel.btn_table.isEnabled()
    panel.btn_table.click()
    assert panel.is_table_view and panel.table.columns == ["name", "price", "tags", "ok"]
    assert column(panel, 1) == ["5", "20", "n/a"]

    header = panel.table.horizontalHeader()
    header.setSortIndicator(1, Qt.SortOrder.DescendingOrder)
    assert column(panel, 1) == ["n/a", "20", "5"]
    header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    assert column(panel, 0) == ["pen", "book", ""]

    panel.btn_table.click()
    assert not panel.is_table_view and panel.tree.topLevelItemCount() == 3
    panel.cleanup()


def test_table_needs_a_list_of_objects(qtbot: QtBot, tmp_path: Path) -> None:
    panel = open_data(qtbot, tmp_path / "plain.json", {"a": [1, 2], "b": {}})
    assert not panel.btn_table.isEnabled()
    panel.toggle_table_view(True)
    assert not panel.is_table_view
    panel.cleanup()


def test_table_shows_records_that_the_tree_leaves_out(qtbot: QtBot, tmp_path: Path) -> None:
    panel = open_data(qtbot, tmp_path / "many.json", [{"n": n} for n in range(3000)])
    assert not panel.truncation_banner.isHidden()
    panel.toggle_table_view(True)
    assert panel.table.shown_rows == 3000 and panel.truncation_banner.isHidden()
    panel.cleanup()


def test_copy_cell_and_row(qtbot: QtBot, tmp_path: Path) -> None:
    panel = open_data(qtbot, tmp_path / "shop.json", SHOP)
    panel.toggle_table_view(True)
    panel.table.copy_cell(0, 2)
    assert QApplication.clipboard().text() == '["x"]'
    panel.table.selectRow(1)
    panel.table.copy_rows()
    assert json.loads(QApplication.clipboard().text()) == SHOP["items"][1]
    panel.cleanup()


def test_expression_in_the_tree_and_back(qtbot: QtBot, tmp_path: Path) -> None:
    panel = open_data(qtbot, tmp_path / "shop.json", SHOP)
    panel.filter_edit.setText("$.items[*].price")
    titles = [panel.tree.topLevelItem(row).text(0) for row in range(panel.tree.topLevelItemCount())]
    assert titles == ["$.items[0].price", "$.items[1].price", "$.items[2].price"]

    panel.filter_edit.setText("$.nothing")
    assert panel.view_stack.currentWidget() is panel.nothing_label

    panel.filter_edit.setText("$.items[")
    assert "9" in panel.filter_count_label.text() and panel.filter_edit.styleSheet()

    panel.filter_edit.setText("book")
    assert not panel.filter_edit.styleSheet() and not panel.tree.topLevelItem(2).isHidden()
    panel.filter_edit.clear()
    assert panel.tree.topLevelItemCount() == 3 and not panel.tree.topLevelItem(0).isHidden()
    panel.cleanup()


def test_copied_subtree_is_complete(qtbot: QtBot, tmp_path: Path) -> None:
    panel = open_data(qtbot, tmp_path / "many.json", {"list": list(range(2500))})
    assert json.loads(panel.get_item_subtree_text(panel.tree.topLevelItem(0))) == list(range(2500))
    panel.cleanup()


# -- source and errors --------------------------------------------------------


def test_minified_source(qtbot: QtBot, tmp_path: Path) -> None:
    panel = open_data(qtbot, tmp_path / "shop.json", json.dumps(SHOP, indent=4))
    panel.toggle_raw_view(True)
    assert not panel.btn_minify.isHidden()
    panel.btn_minify.click()
    assert panel.raw_viewer.toPlainText() == json.dumps(SHOP, separators=(",", ":"))
    panel.btn_minify.click()
    assert panel.raw_viewer.toPlainText().startswith("{\n  ")
    panel.cleanup()


@pytest.mark.parametrize(("name", "content", "position"), [
    ("a.json", '{\n  "b": [1, 2,, 3]\n}', (2, 14)),
    ("a.jsonl", '{"a": 1}\n\n{"a": }\n', (3, 7)),
    ("a.yaml", "a: 1\nb:\n  - x\n - y\n", (4, 2)),
    ("a.toml", "a = 1\nb = = 2\n", (2, 5)),
    ("a.xml", "<a>\n  <b></c>\n</a>", (2, 8)),
])
def test_error_position_and_jump(
    qtbot: QtBot, tmp_path: Path, name: str, content: str, position: tuple[int, int]
) -> None:
    panel = open_data(qtbot, tmp_path / name, content)
    assert not panel.btn_error_line.isHidden()
    assert panel.btn_error_line.text().endswith(f" {position[0]}:{position[1]}")
    panel.btn_error_line.click()
    cursor = panel.raw_viewer.textCursor()
    assert panel.is_raw_view and (cursor.blockNumber() + 1, cursor.positionInBlock() + 1) == position
    assert panel.raw_viewer.extraSelections()
    panel.cleanup()


def test_the_next_file_starts_as_a_tree(qtbot: QtBot, tmp_path: Path, big_jsonl: Path) -> None:
    panel = open_big(qtbot, big_jsonl)
    path = tmp_path / "shop.json"
    path.write_text(json.dumps(SHOP), encoding="utf-8")
    panel.load(str(path))
    settle(qtbot, panel)
    assert not panel.is_table_view and panel.tree.topLevelItemCount() == 3
    assert panel.btn_toggle_view.isEnabled()
    panel.cleanup()
    assert len(panel.table.records) == 0
