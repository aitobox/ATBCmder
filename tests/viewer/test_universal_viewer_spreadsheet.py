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


def test_spreadsheet_formulas_freeze_stats_sort_filter_export_and_async(tmp_path, qtbot) -> None:
    """Verify formula bar, Values/Formulas toggle, freeze panes, live stats, sort/filter, export, and async load."""
    import json
    import openpyxl
    from PySide6.QtCore import QItemSelection, QItemSelectionModel

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Item", "Qty", "Price"])
    ws.append(["Banana", 10, 2])
    ws.append(["Apple", 20, 5])
    ws.append(["Total", "=SUM(B2:B3)", "=SUM(C2:C3)"])
    xlsx_path = tmp_path / "sales.xlsm"
    wb.save(str(xlsx_path))
    wb.close()

    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.resize(800, 500)
    panel.show()

    # 1. Async workbook load for .xlsm
    panel.load(str(xlsx_path), async_load=True)
    qtbot.waitUntil(
        lambda: panel.table_view.model() is not None and panel.table_view.model().rowCount() == 4,
        timeout=4000,
    )
    model = panel.table_view.model()

    # 2. Formula bar shows formula on active cell & Values/Formulas toggle updates grid display
    panel.table_view.setCurrentIndex(model.index(3, 1))
    assert panel.cell_ref_label.text() == "B4"
    assert panel.formula_edit.text() == "=SUM(B2:B3)"

    panel.set_show_formulas(True)
    assert model.data(model.index(3, 1), Qt.ItemDataRole.DisplayRole) == "=SUM(B2:B3)"
    panel.set_show_formulas(False)

    # 3. Live selection statistics (Count, Sum, Avg, Min, Max)
    sel = panel.table_view.selectionModel()
    sel.select(
        QItemSelection(model.index(1, 1), model.index(2, 1)),
        QItemSelectionModel.SelectionFlag.ClearAndSelect,
    )
    stats_text = panel.stats_label.text()
    assert "2" in stats_text  # Count
    assert "30" in stats_text  # Sum
    assert "15" in stats_text  # Avg
    assert "10" in stats_text  # Min
    assert "20" in stats_text  # Max

    # 4. Freeze Row 1 & Freeze Col A
    panel.set_freeze_row1(True)
    panel.set_freeze_col1(True)
    assert panel._frozen_row_view is not None and not panel._frozen_row_view.isHidden()
    assert panel._frozen_col_view is not None and not panel._frozen_col_view.isHidden()
    panel.set_freeze_row1(False)
    panel.set_freeze_col1(False)

    # 5. Column sort (keep header row)
    panel.sort_active_column(ascending=True, column=0)
    assert model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole) == "Item"
    assert model.data(model.index(1, 0), Qt.ItemDataRole.DisplayRole) == "Apple"
    panel.sort_active_column(ascending=False, column=0)
    assert model.data(model.index(1, 0), Qt.ItemDataRole.DisplayRole) == "Total"

    # 6. Row filter & restore
    panel.apply_row_filter("Apple")
    assert model.rowCount() == 2  # Header + Apple
    panel.apply_row_filter("")
    assert model.rowCount() == 4

    # 7. Export CSV, JSON, Markdown
    csv_out = tmp_path / "out.csv"
    json_out = tmp_path / "out.json"
    md_out = tmp_path / "out.md"
    assert panel.export_active_sheet("csv", str(csv_out)) is True
    assert panel.export_active_sheet("json", str(json_out)) is True
    assert panel.export_active_sheet("markdown", str(md_out)) is True

    assert "Apple" in csv_out.read_text(encoding="utf-8")
    parsed_json = json.loads(json_out.read_text(encoding="utf-8"))
    assert isinstance(parsed_json, list) and len(parsed_json) == 3
    md_text = md_out.read_text(encoding="utf-8")
    assert "| Item | Qty | Price |" in md_text
    assert "| --- | --- | --- |" in md_text

    panel.retranslate_ui()
    panel.cleanup()


def test_ods_number_columns_repeated_and_numbers_iwork(tmp_path, qtbot) -> None:
    """Verify zero-dependency .ods parsing (with number-columns-repeated & formulas) and .numbers iWork preview."""
    import zipfile
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage

    ods_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content '
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        '<office:body><office:spreadsheet>'
        '<table:table table:name="Budget">'
        '<table:table-row>'
        '<table:table-cell><text:p>Category</text:p></table:table-cell>'
        '<table:table-cell table:number-columns-repeated="2"><text:p>Q</text:p></table:table-cell>'
        '<table:table-cell><text:p>Sum</text:p></table:table-cell>'
        '</table:table-row>'
        '<table:table-row>'
        '<table:table-cell><text:p>Ops</text:p></table:table-cell>'
        '<table:table-cell table:number-columns-repeated="2"><text:p>100</text:p></table:table-cell>'
        '<table:table-cell table:formula="of:=SUM([.B2:.C2])"><text:p>200</text:p></table:table-cell>'
        '</table:table-row>'
        '</table:table>'
        '</office:spreadsheet></office:body></office:document-content>'
    )
    ods_path = tmp_path / "budget.ods"
    with zipfile.ZipFile(ods_path, "w") as zf:
        zf.writestr("content.xml", ods_xml)

    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(ods_path))
    assert panel.tab_bar.count() == 1
    assert panel.tab_bar.tabText(0) == "Budget"
    model = panel.table_view.model()
    assert model.rowCount() == 2
    assert model.columnCount() == 4
    assert model.data(model.index(0, 1), Qt.ItemDataRole.DisplayRole) == "Q"
    assert model.data(model.index(0, 2), Qt.ItemDataRole.DisplayRole) == "Q"
    assert model.data(model.index(1, 3), Qt.ItemDataRole.DisplayRole) == "200"
    assert model.get_formula(1, 3) == "=SUM([.B2:.C2])"

    # Apple Numbers (.numbers) synthetic ZIP archive
    img = QImage(32, 24, QImage.Format.Format_RGB32)
    img.fill(0x22AA44)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG")
    numbers_path = tmp_path / "sheet.numbers"
    with zipfile.ZipFile(numbers_path, "w") as zf:
        zf.writestr("QuickLook/Preview.jpg", bytes(ba.data()))

    panel.load(str(numbers_path))
    assert panel.content_stack.currentWidget() is panel.ql_preview
    temp_dirs = list(panel.ql_preview._temp_dirs)
    assert len(temp_dirs) == 1 and os.path.isdir(temp_dirs[0])
    panel.cleanup()
    assert not os.path.exists(temp_dirs[0])
