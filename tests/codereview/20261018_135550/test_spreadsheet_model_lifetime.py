"""Spreadsheet replacement must release retired, exclusively owned models."""

import weakref
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QItemSelectionModel
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot
from shiboken6 import isValid

from atbcmder.ui.universal_viewer.spreadsheet_panel import (
    SpreadsheetPanel,
    VirtualSpreadsheetModel,
)


def drain_deferred_deletes() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_replacement_releases_old_model_and_selection(qtbot: QtBot) -> None:
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    closed: list[int] = []
    selection_counts: list[int] = []

    def rows(number: int) -> Iterator[list[str]]:
        try:
            for index in range(1000):
                yield [f"sheet-{number}-row-{index}"]
        finally:
            closed.append(number)

    for number in range(5):
        old = panel.table_view.model()
        old_ref = weakref.ref(old) if old is not None else None
        old_selection = panel.table_view.selectionModel()
        del old
        panel._set_model(VirtualSpreadsheetModel(rows(number), parent=panel))
        drain_deferred_deletes()
        if old_ref is not None:
            assert old_ref() is None
            assert not isValid(old_selection)
        assert len(panel.findChildren(VirtualSpreadsheetModel)) == 1
        assert panel.table_view.model().canFetchMore()
        selection_counts.append(len(panel.findChildren(QItemSelectionModel)))
    # Headers also own selection models; check a plateau, not a Qt-specific count.
    assert selection_counts[1:] == [selection_counts[1]] * 4
    assert closed == [0, 1, 2, 3]
    panel.cleanup()
    panel.cleanup()
    drain_deferred_deletes()
    assert closed == [0, 1, 2, 3, 4]
    assert panel.table_view.model() is None
    assert not panel.findChildren(VirtualSpreadsheetModel)


def test_setting_current_model_again_preserves_lazy_rows_and_selection(qtbot: QtBot) -> None:
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    model = VirtualSpreadsheetModel(([str(i)] for i in range(1200)), parent=panel)
    panel._set_model(model)
    panel.table_view.setCurrentIndex(model.index(2, 0))
    selection = panel.table_view.selectionModel()
    panel._set_model(model)
    drain_deferred_deletes()
    assert isValid(model)
    assert panel.table_view.selectionModel() is selection
    assert panel.table_view.currentIndex().row() == 2
    assert model.canFetchMore()
    model.fetchMore()
    assert model.rowCount() == 1000
    panel.cleanup()


def test_foreign_owned_model_is_not_disposed(qtbot: QtBot) -> None:
    panel = SpreadsheetPanel()
    owner = QWidget()
    qtbot.addWidget(panel)
    qtbot.addWidget(owner)
    model = VirtualSpreadsheetModel(([str(i)] for i in range(1200)), parent=owner)
    panel._set_model(model)
    panel.cleanup()
    drain_deferred_deletes()
    assert isValid(model)
    assert model.canFetchMore()
    model.close()


def test_xlsx_switches_keep_only_current_model(qtbot: QtBot, tmp_path: Path) -> None:
    import openpyxl

    book = openpyxl.Workbook()
    book.active.title = "First"
    second = book.create_sheet("Second")
    for index in range(1200):
        book.active.append(["first", str(index)])
        second.append(["second", str(index)])
    filepath = tmp_path / "sheets.xlsx"
    book.save(filepath)
    book.close()
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(filepath))
    for index in [1, 0] * 10:
        panel.tab_bar.setCurrentIndex(index)
        model = panel.table_view.model()
        assert model.rowCount() == 500
        model.fetchMore()
        assert model.rowCount() == 1000
        drain_deferred_deletes()
        assert len(panel.findChildren(VirtualSpreadsheetModel)) == 1
        expected = "first" if index == 0 else "second"
        panel._find_cell(expected)
        assert panel.table_view.currentIndex().data() == expected
        assert "A1" in panel.status_label.text()
        panel.copy_selection_to_clipboard()
        assert QApplication.clipboard().text() == expected
    panel.cleanup()
    drain_deferred_deletes()
    assert panel._current_wb is None
    assert not panel.findChildren(VirtualSpreadsheetModel)


@pytest.mark.parametrize("filename, content", [("empty.csv", ""), ("bad.xlsx", "bad zip"), ("ok.csv", "a,b\n1,2\n")])
def test_reload_retires_previous_csv_model(
    qtbot: QtBot, tmp_path: Path, filename: str, content: str
) -> None:
    source = tmp_path / "initial.csv"
    source.write_text("key,value\nold,123\n", encoding="utf-8")
    target = tmp_path / filename
    target.write_text(content, encoding="utf-8")
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(source))
    previous = weakref.ref(panel.table_view.model())
    panel.load(str(target))
    drain_deferred_deletes()
    assert previous() is None
    assert len(panel.findChildren(VirtualSpreadsheetModel)) == 1
    assert panel.table_view.model().rowCount() == (2 if filename == "ok.csv" else 0)
    assert panel.error_banner.isHidden() == (filename != "bad.xlsx")
    panel.cleanup()
    panel.cleanup()
    drain_deferred_deletes()
    assert not panel.findChildren(VirtualSpreadsheetModel)
