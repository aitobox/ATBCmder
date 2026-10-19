"""Incremental table dimensions are published inside Qt's notification transactions."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPersistentModelIndex, Qt
from PySide6.QtWidgets import QTableView
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer.spreadsheet_panel import VirtualSpreadsheetModel


@pytest.mark.parametrize("count", [0, 1, 499, 500, 501, 1200])
def test_batch_boundaries_publish_old_then_new_counts(qtbot: QtBot, count: int) -> None:
    model = VirtualSpreadsheetModel(([str(i)] for i in range(count)))
    view = QTableView()
    qtbot.addWidget(view)
    view.setModel(model)
    events: list[tuple[str, int, int, int]] = []
    model.rowsAboutToBeInserted.connect(lambda parent, first, last: events.append(("before", model.rowCount(), first, last)))
    model.rowsInserted.connect(lambda parent, first, last: events.append(("after", model.rowCount(), first, last)))
    assert model.rowCount() == min(500, count)
    while model.canFetchMore():
        old_count = model.rowCount()
        model.fetchMore()
        new_count = model.rowCount()
        assert new_count > old_count
        assert events[-2:] == [("before", old_count, old_count, new_count - 1), ("after", new_count, old_count, new_count - 1)]
    assert model.rowCount() == count
    before = list(events)
    model.fetchMore()
    assert events == before
    model.close()


def test_later_column_growth_preserves_selection_and_persistent_index(qtbot: QtBot) -> None:
    model = VirtualSpreadsheetModel(([i] if i < 500 else [i, "extra"] for i in range(1200)))
    view = QTableView()
    qtbot.addWidget(view)
    view.setModel(model)
    view.setCurrentIndex(model.index(10, 0))
    persistent = QPersistentModelIndex(model.index(10, 0))
    phases: list[tuple[str, int, int]] = []
    model.columnsAboutToBeInserted.connect(lambda *args: phases.append(("columns-before", model.rowCount(), model.columnCount())))
    model.columnsInserted.connect(lambda *args: phases.append(("columns-after", model.rowCount(), model.columnCount())))
    model.rowsAboutToBeInserted.connect(lambda *args: phases.append(("rows-before", model.rowCount(), model.columnCount())))
    model.rowsInserted.connect(lambda *args: phases.append(("rows-after", model.rowCount(), model.columnCount())))
    model.modelReset.connect(lambda: pytest.fail("Incremental inserts must not reset the model"))
    model.fetchMore()
    assert phases == [("columns-before", 500, 1), ("columns-after", 500, 2), ("rows-before", 500, 2), ("rows-after", 1000, 2)]
    assert persistent.isValid()
    assert persistent.data() == "10"
    assert view.currentIndex().row() == 10
    assert view.selectionModel().isSelected(model.index(10, 0))
    assert model.data(model.index(900, 1)) == "extra"
    assert model.data(model.index(10, 1)) == ""
    assert model.headerData(1, Qt.Orientation.Horizontal) == "B"
    model.close()


def test_notification_callbacks_cannot_reenter_fetch(qtbot: QtBot) -> None:
    model = VirtualSpreadsheetModel(([str(i)] for i in range(1200)))
    model.rowsAboutToBeInserted.connect(lambda *args: model.fetchMore())
    model.rowsInserted.connect(lambda *args: model.fetchMore())
    model.fetchMore()
    assert model.rowCount() == 1000
    assert model.canFetchMore()
    model.close()


def test_partial_batch_on_reader_error_is_published_consistently(qtbot: QtBot) -> None:
    def rows() -> Iterator[list[int]]:
        for index in range(750):
            yield [index]
        raise OSError("simulated reader failure")

    model = VirtualSpreadsheetModel(rows(), headers=["Number"])
    observed: list[tuple[int, int, int]] = []
    model.rowsAboutToBeInserted.connect(lambda parent, first, last: observed.append((model.rowCount(), first, last)))
    model.fetchMore()
    assert observed == [(500, 500, 749)]
    assert model.rowCount() == 750
    assert model.headerData(0, Qt.Orientation.Horizontal) == "Number"
    assert not model.canFetchMore()
    model.close()


def test_close_during_notification_finishes_transaction_and_stops_reader(qtbot: QtBot) -> None:
    closed: list[bool] = []

    def rows() -> Iterator[list[int]]:
        try:
            for index in range(1200):
                yield [index]
        finally:
            closed.append(True)

    model = VirtualSpreadsheetModel(rows())
    finished: list[int] = []
    model.rowsAboutToBeInserted.connect(lambda *args: model.close())
    model.rowsInserted.connect(lambda *args: finished.append(model.rowCount()))
    model.fetchMore()
    assert finished == [1000]
    assert closed == [True]
    assert not model.canFetchMore()
    model.fetchMore()
    assert model.rowCount() == 1000


def test_empty_rows_keep_valid_row_transactions(qtbot: QtBot) -> None:
    model = VirtualSpreadsheetModel(([] for _ in range(501)))
    before: list[int] = []
    model.rowsAboutToBeInserted.connect(lambda *args: before.append(model.rowCount()))
    model.fetchMore()
    assert before == [500]
    assert model.rowCount() == 501
    assert model.columnCount() == 0
    model.close()
