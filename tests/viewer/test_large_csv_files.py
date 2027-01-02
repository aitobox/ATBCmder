"""CSV files of any size: row index, filters, order, statistics, search, copying, and export."""
from __future__ import annotations

import csv
import io
import json
import random
from pathlib import Path
from typing import Callable

import pytest
from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer import csv_rows
from atbcmder.ui.universal_viewer.csv_model import CsvTableModel
from atbcmder.ui.universal_viewer.csv_rows import CsvFormat, CsvRows, index_rows
from atbcmder.ui.universal_viewer.sheet_filters import Arrangement, ColumnFilter, FilterKind
from atbcmder.ui.universal_viewer.spreadsheet_helpers import (
    compute_selection_stats,
    export_sheet,
    format_stat_number,
)
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel, sniff_csv_format


def _never() -> None:
    return None


def _rows(raw: bytes, delimiter: str = ",", encoding: str = "utf-8") -> tuple[CsvRows, list[list[str]]]:
    rows = CsvRows(lambda: io.BytesIO(raw), CsvFormat(encoding, delimiter))
    assert index_rows(io.BytesIO(raw), delimiter, _never, rows.add) == len(rows)
    return rows, [cells for _number, cells in rows.walk(None, _never)]


# -- row index -------------------------------------------------------------

@pytest.mark.parametrize("chunk", [1, 3, 64, 4096])
def test_index_agrees_with_the_csv_module(monkeypatch: pytest.MonkeyPatch, chunk: int) -> None:
    monkeypatch.setattr(csv_rows, "CHUNK_BYTES", chunk)
    monkeypatch.setattr(csv_rows.time, "sleep", lambda _seconds: None)  # one pause per tiny chunk
    rnd = random.Random(chunk)
    cells = ["", "a", 'q"q', "x,y", "one\ntwo", "one\r\ntwo", '"', "é", "12"]
    for _ in range(60):
        data = [[rnd.choice(cells) for _ in range(rnd.randint(2, 4))] for _ in range(rnd.randint(1, 150))]
        text = io.StringIO(newline="")
        csv.writer(text, lineterminator=rnd.choice(["\n", "\r\n"])).writerows(data)
        rows, found = _rows(text.getvalue().encode())
        assert found == data
        picked = [rnd.randrange(len(data)) for _ in range(5)]
        assert [cells for _, cells in rows.walk(picked, _never)] == [data[row] for row in picked]


@pytest.mark.parametrize(("raw", "expected"), [
    (b"", []),
    (b"a,b", [["a", "b"]]),
    (b"\xef\xbb\xbfa\nb\n", [["a"], ["b"]]),
    (b"a\n\nb\n", [["a"], [], ["b"]]),
    (b'pipe,5" wide\nnext,1\n', [["pipe", '5" wide'], ["next", "1"]]),
    (b'a,"never closed\nb,1\nc,2\n', [["a", "never closed"], ["b", "1"], ["c", "2"]]),
])
def test_index_of_unusual_files(raw: bytes, expected: list[list[str]]) -> None:
    assert _rows(raw)[1] == expected


def test_many_stray_quotes_do_not_read_the_file_again_and_again() -> None:
    raw = b'x,"open\n' * 3000
    reads = 0

    class Counted(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            nonlocal reads
            reads += 1
            return super().read(size)

    rows = CsvRows(lambda: io.BytesIO(raw), CsvFormat())
    assert index_rows(Counted(raw), ",", _never, rows.add) in range(1500, 3001)
    assert reads < 100


def test_format_detection() -> None:
    assert sniff_csv_format("naïve;b\n1;2\n".encode(), False) == CsvFormat("utf-8-sig", ";")
    assert sniff_csv_format(b"a\tb\n", True).delimiter == "\t"
    assert sniff_csv_format("a,b\n1,2\n".encode("utf-16"), False).encoding == "utf-16"
    assert sniff_csv_format(b"single\ncolumn\n", False).encoding


# -- filters, order, statistics --------------------------------------------

ROWS = [["name", "n"], ["Pear", "10"], ["apple", "9"], ["", "x"], ["Fig", ""], ["pear", "$1,000"]]


def _apply(**options: object) -> list[int]:
    return list(Arrangement(**options).apply(enumerate(ROWS)))  # type: ignore[arg-type]


def test_filters_keep_the_first_row() -> None:
    assert _apply(text="PEAR") == [0, 1, 5]
    assert _apply(filters=(ColumnFilter(0, FilterKind.EQUALS, "pear"),)) == [0, 1, 5]
    assert _apply(filters=(ColumnFilter(0, FilterKind.CONTAINS, "p"),)) == [0, 1, 2, 5]
    assert _apply(filters=(ColumnFilter(0, FilterKind.EMPTY),)) == [0, 3]
    assert _apply(filters=(ColumnFilter(1, FilterKind.NOT_EMPTY), ColumnFilter(0, FilterKind.CONTAINS, "p"))) == [0, 1, 2, 5]
    assert _apply(filters=(ColumnFilter(7, FilterKind.EMPTY),)) == [0, 1, 2, 3, 4, 5]
    assert _apply(filters=(ColumnFilter(1, FilterKind.EQUALS, "1000"),)) == [0, 5]


def test_sorting_compares_numbers_as_numbers_and_puts_empty_cells_last() -> None:
    assert _apply(sort=(1, True)) == [0, 2, 1, 5, 3, 4]
    assert _apply(sort=(1, False)) == [0, 3, 5, 1, 2, 4]
    assert _apply(sort=(0, True), text="p") == [0, 2, 1, 5]


def test_statistics_are_exact() -> None:
    stats = compute_selection_stats(["999.99"] * 6 + ["", "text"])
    assert (stats.count, stats.numeric_count) == (7, 6)
    assert format_stat_number(stats.total) == "5999.94"
    assert format_stat_number(0.1 + 0.2) == "0.3"
    assert format_stat_number(3.0) == "3"


# -- export ----------------------------------------------------------------

def test_export_formats(tmp_path: Path) -> None:
    rows = [["a", "a", ""], ["1", 'x "q"'], ["line\nbreak", "p|q", "é"]]
    for fmt in ("csv", "json", "markdown"):
        export_sheet(fmt, iter(rows), 3, str(tmp_path / fmt))
    with open(tmp_path / "csv", encoding="utf-8", newline="") as stream:
        assert list(csv.reader(stream)) == rows
    assert json.loads((tmp_path / "json").read_text(encoding="utf-8")) == [
        {"a": "1", "a_2": 'x "q"', "col_3": ""}, {"a": "line\nbreak", "a_2": "p|q", "col_3": "é"}]
    assert (tmp_path / "markdown").read_text(encoding="utf-8").splitlines() == [
        "| a | a |  |", "| --- | --- | --- |", '| 1 | x "q" |  |', "| line<br>break | p\\|q | é |"]
    export_sheet("json", iter([["only"]]), 1, str(tmp_path / "one"))
    assert json.loads((tmp_path / "one").read_text(encoding="utf-8")) == [["only"]]
    export_sheet("json", iter([]), 0, str(tmp_path / "none"))
    assert json.loads((tmp_path / "none").read_text(encoding="utf-8")) == []


def test_failed_export_leaves_no_file(tmp_path: Path) -> None:
    def rows():
        yield ["a"]
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        export_sheet("csv", rows(), 1, str(tmp_path / "out.csv"))
    assert not (tmp_path / "out.csv").exists()


# -- panel -----------------------------------------------------------------

COUNT = 3000


@pytest.fixture
def panel(tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch) -> SpreadsheetPanel:
    monkeypatch.setattr(SpreadsheetPanel, "INDEX_CSV_BYTES", 1000)
    path = tmp_path / "big.csv"
    with open(path, "w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["id", "city", "note"])
        writer.writerows([row, ("Oslo", "Paris")[row % 2], "two\nlines" if row % 100 == 0 else ""]
                         for row in range(1, COUNT + 1))
    result = SpreadsheetPanel()
    qtbot.addWidget(result)
    with qtbot.waitSignal(result.workbook_loaded, timeout=5000):
        result.load(str(path))
    yield result
    result.cleanup()


def _model(panel: SpreadsheetPanel) -> CsvTableModel:
    model = panel.table_view.model()
    assert isinstance(model, CsvTableModel)
    return model


def _cell(panel: SpreadsheetPanel, qtbot, row: int, column: int) -> str:
    model = _model(panel)
    qtbot.waitUntil(lambda: model.cell_text(row, column) is not None, timeout=5000)
    return model.cell_text(row, column) or ""


def _settle(panel: SpreadsheetPanel, qtbot, start: Callable[[], object]) -> CsvTableModel:
    model = _model(panel)
    with qtbot.waitSignal(model.arranged, timeout=5000):
        start()
    return model


def test_rows_are_read_when_they_are_shown(panel: SpreadsheetPanel, qtbot) -> None:
    model = _model(panel)
    assert (model.rowCount(), model.columnCount()) == (COUNT + 1, 3)
    assert model.data(model.index(1, 0)) == "1"
    assert model.data(model.index(COUNT, 0)) == "…"
    assert _cell(panel, qtbot, COUNT, 0) == str(COUNT)
    assert _cell(panel, qtbot, 100, 2) == "two\nlines"
    assert str(COUNT + 1) in panel.status_label.text()


def test_filter_sort_and_clear(panel: SpreadsheetPanel, qtbot) -> None:
    bar = panel.column_filter_bar
    panel.filter_column(1)
    assert not bar.isHidden() and bar.column_combo.currentText() == "B – city"
    bar.kind_combo.setCurrentIndex(bar.kind_combo.findData(FilterKind.EQUALS))
    bar.value_edit.setText("oslo")
    model = _settle(panel, qtbot, bar.add_from_fields)
    assert model.rowCount() == COUNT // 2 + 1
    assert len(bar.chip_texts()) == 1 and "oslo" in bar.chip_texts()[0]
    _settle(panel, qtbot, lambda: panel.sort_active_column(ascending=True, column=2))
    assert _cell(panel, qtbot, 0, 0) == "id"
    assert _cell(panel, qtbot, 1, 0) == "100"
    assert model.headerData(1, Qt.Orientation.Vertical) == "101"  # its place in the file
    _settle(panel, qtbot, lambda: panel.sort_active_column(ascending=True, column=2))  # again: file order
    assert _cell(panel, qtbot, 1, 0) == "2"
    _settle(panel, qtbot, bar.btn_clear.click)
    assert model.rowCount() == COUNT + 1 and not bar.filters


def test_statistics_and_copy_of_rows_that_are_not_loaded(panel: SpreadsheetPanel, qtbot) -> None:
    panel.table_view.selectColumn(0)
    total = COUNT * (COUNT + 1) // 2
    qtbot.waitUntil(lambda: str(total) in panel.stats_label.text(), timeout=5000)
    assert f"{COUNT + 1:,}" in panel.stats_label.text()
    model = _model(panel)
    panel.table_view.selectionModel().select(
        QItemSelection(model.index(1998, 0), model.index(1999, 1)),
        QItemSelectionModel.SelectionFlag.ClearAndSelect)
    QApplication.clipboard().setText("")
    panel.copy_selection_to_clipboard()
    qtbot.waitUntil(lambda: QApplication.clipboard().text() == "1998\tOslo\n1999\tParis", timeout=5000)


def test_copying_a_huge_selection_is_refused(panel: SpreadsheetPanel, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SpreadsheetPanel, "MAX_COPIED_CELLS", 100)
    panel.table_view.selectAll()
    QApplication.clipboard().setText("before")
    panel.copy_selection_to_clipboard()
    assert QApplication.clipboard().text() == "before"
    assert not panel.error_banner.isHidden()


def test_search_visits_matches_in_both_directions(panel: SpreadsheetPanel, qtbot) -> None:
    def found(text: str, forward: bool) -> int:
        panel._find_cell(text, forward)
        qtbot.waitUntil(lambda: not panel._search_job.is_running, timeout=5000)
        return panel.table_view.currentIndex().row()

    assert [found("299", True) for _ in range(3)] == [299, 1299, 2299]
    assert found("299", False) == 1299
    assert found("2999", True) == 2999
    assert found("2999", True) == 2999  # wraps around


def test_export_runs_in_the_background(panel: SpreadsheetPanel, qtbot, tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    _settle(panel, qtbot, lambda: panel.apply_row_filter("oslo"))
    assert panel.export_active_sheet("json", str(target))
    qtbot.waitUntil(lambda: not panel._export_job.is_running, timeout=5000)
    records = json.loads(target.read_text(encoding="utf-8"))
    assert len(records) == COUNT // 2 and records[0] == {"id": "2", "city": "Oslo", "note": ""}
    assert str(COUNT // 2 + 1) in panel.job_bar.label.text()


def test_export_never_overwrites_the_open_file(panel: SpreadsheetPanel) -> None:
    before = Path(panel.filepath).read_bytes()
    assert panel.export_active_sheet("csv", panel.filepath) is False
    assert Path(panel.filepath).read_bytes() == before
    assert not panel.error_banner.isHidden()


def test_cleanup_stops_all_work(panel: SpreadsheetPanel, qtbot) -> None:
    panel.apply_row_filter("1")
    panel.cleanup()
    assert panel.table_view.model() is None
    assert not panel._index_job.is_running and not panel._search_job.is_running
    qtbot.wait(50)
    assert panel.table_view.model() is None


def test_formulas_follow_their_rows(tmp_path: Path, qtbot) -> None:
    from openpyxl import Workbook

    path = tmp_path / "book.xlsx"
    book = Workbook()
    for row in (["name", "n"], ["b", 2], ["a", "=1+2"]):
        book.active.append(row)
    book.save(path)
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path), async_load=False)
    model = panel.table_view.model()
    assert model.get_formula(2, 1) == "=1+2"
    panel.sort_active_column(ascending=True, column=0)
    assert model.cell_text(1, 0) == "a"
    assert model.get_formula(1, 1) == "=1+2" and model.get_formula(2, 1) is None
    panel.table_view.setCurrentIndex(model.index(1, 1))
    assert panel.cell_ref_label.text() == "B3"
    panel.cleanup()
