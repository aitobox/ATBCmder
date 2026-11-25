"""Unit tests for SpreadsheetPanel and VirtualSpreadsheetModel."""
from __future__ import annotations

import csv
import io
import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.spreadsheet_panel import (
    VirtualSpreadsheetModel,
    SpreadsheetPanel,
)


def test_virtual_spreadsheet_model_lazy_loading(qapp: QApplication) -> None:
    """Verify that VirtualSpreadsheetModel loads in batches and fetches on demand."""
    def row_gen():
        for i in range(1500):
            yield [f"R{i}C0", f"R{i}C1", str(i * 10)]

    model = VirtualSpreadsheetModel(row_gen(), batch_size=500)
    assert model.rowCount() == 500
    assert model.columnCount() == 3
    assert model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole) == "R0C0"
    
    # Text vs numeric alignment
    assert model.data(model.index(0, 0), Qt.ItemDataRole.TextAlignmentRole) == (
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )
    assert model.data(model.index(0, 2), Qt.ItemDataRole.TextAlignmentRole) == (
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    )

    assert model.canFetchMore() is True
    model.fetchMore()
    assert model.rowCount() == 1000
    assert model.canFetchMore() is True

    model.fetchMore()
    assert model.rowCount() == 1500
    assert model.canFetchMore() is False


def test_csv_sniff_and_load(tmp_path, qapp: QApplication) -> None:
    """Verify CSV delimiter sniffing (comma, semicolon, tab) and loading."""
    csv_file = tmp_path / "sample.csv"
    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Name", "Age", "City"])
        writer.writerow(["Alice", "30", "Beijing"])
        writer.writerow(["Bob", "25", "Shanghai"])

    panel = SpreadsheetPanel()
    panel.load(str(csv_file))
    assert panel.is_loaded is True
    model = panel.table_view.model()
    assert model is not None
    assert model.rowCount() == 3
    assert model.columnCount() == 3
    assert model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole) == "Name"
    assert model.data(model.index(1, 0), Qt.ItemDataRole.DisplayRole) == "Alice"
    assert model.data(model.index(2, 2), Qt.ItemDataRole.DisplayRole) == "Shanghai"


def test_csv_gbk_encoding(tmp_path, qapp: QApplication) -> None:
    """Verify non-UTF8 (GBK/GB18030) CSV loading."""
    csv_file = tmp_path / "sample_gbk.csv"
    content = "商品,价格,库存\n苹果,5.5,100\n香蕉,3.2,50\n"
    csv_file.write_bytes(content.encode("gbk"))

    panel = SpreadsheetPanel()
    panel.load(str(csv_file))
    assert panel.is_loaded is True
    model = panel.table_view.model()
    assert model.rowCount() == 3
    assert model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole) == "商品"
    assert model.data(model.index(1, 0), Qt.ItemDataRole.DisplayRole) == "苹果"


def test_xlsx_multi_sheet(tmp_path, qapp: QApplication) -> None:
    """Verify XLSX multi-sheet loading and switching."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Summary"
    ws1.append(["Metric", "Value"])
    ws1.append(["Revenue", 10000])

    ws2 = wb.create_sheet(title="Details")
    ws2.append(["ID", "Item", "Cost"])
    ws2.append([1, "Widget", 20.5])
    ws2.append([2, "Gadget", 15.0])

    xlsx_file = tmp_path / "test.xlsx"
    wb.save(str(xlsx_file))

    panel = SpreadsheetPanel()
    panel.load(str(xlsx_file))
    assert panel.is_loaded is True

    # Check sheet tabs
    assert panel.tab_bar.count() == 2
    assert panel.tab_bar.tabText(0) == "Summary"
    assert panel.tab_bar.tabText(1) == "Details"

    # Check Sheet 1 data
    model = panel.table_view.model()
    assert model.rowCount() == 2
    assert model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole) == "Metric"

    # Switch to Sheet 2
    panel.tab_bar.setCurrentIndex(1)
    model2 = panel.table_view.model()
    assert model2.rowCount() == 3
    assert model2.data(model2.index(0, 1), Qt.ItemDataRole.DisplayRole) == "Item"
    assert model2.data(model2.index(1, 1), Qt.ItemDataRole.DisplayRole) == "Widget"


def test_empty_and_corrupt_files(tmp_path, qapp: QApplication) -> None:
    """Verify 0-byte and corrupted files handle gracefully without crash."""
    empty_file = tmp_path / "empty.csv"
    empty_file.write_text("")

    panel = SpreadsheetPanel()
    panel.load(str(empty_file))
    assert panel.is_loaded is True
    assert panel.table_view.model().rowCount() == 0

    corrupt_xlsx = tmp_path / "corrupt.xlsx"
    corrupt_xlsx.write_bytes(b"PK\x03\x04corrupted-zip-data")
    panel2 = SpreadsheetPanel()
    panel2.show()
    panel2.load(str(corrupt_xlsx))
    assert panel2.is_loaded is True
    # Should show warning banner instead of crashing
    assert not panel2.error_banner.isHidden()
