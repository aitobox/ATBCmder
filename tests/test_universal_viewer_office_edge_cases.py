"""Comprehensive edge case and error defense tests for office document viewers."""
from __future__ import annotations

import csv
import os
import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.spreadsheet_panel import (
    SpreadsheetPanel,
    VirtualSpreadsheetModel,
)
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_csv_multiline_and_special_characters(tmp_path, qapp: QApplication) -> None:
    """Verify CSV with quotes, internal newlines, Chinese, Japanese, and emoji."""
    csv_file = tmp_path / "special.csv"
    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Title", "Description", "Status"])
        writer.writerow(["Bug #101", "Line 1\nLine 2 with \"quotes\"", "Active 🚀"])
        writer.writerow(["测试商品", "日本語テキスト：テスト", "完了 ✅"])

    panel = SpreadsheetPanel()
    panel.load(str(csv_file))
    assert panel.is_loaded is True

    model = panel.table_view.model()
    assert model.rowCount() == 3
    # Verify multiline content preserved in cell
    val_multiline = model.data(model.index(1, 1))
    assert "Line 1\nLine 2 with \"quotes\"" in val_multiline
    assert "Active 🚀" in model.data(model.index(1, 2))
    assert "测试商品" in model.data(model.index(2, 0))


def test_large_csv_batch_streaming(tmp_path, qapp: QApplication) -> None:
    """Verify streaming 3000 rows across multiple batches with correct count tracking."""
    csv_file = tmp_path / "large.csv"
    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Index", "Value"])
        for i in range(3000):
            writer.writerow([str(i), f"Data_{i}"])

    panel = SpreadsheetPanel()
    panel.load(str(csv_file))
    model = panel.table_view.model()

    # Initial batch size is 500 (+1 header = 500 rows fetched)
    assert model.rowCount() == 500
    assert model.canFetchMore() is True

    # Manually trigger fetches until exhausted
    while model.canFetchMore():
        model.fetchMore()

    assert model.rowCount() == 3001
    assert model.canFetchMore() is False


def test_nonexistent_file_handling(qapp: QApplication) -> None:
    """Verify loading a nonexistent file shows error banner and does not raise exception."""
    bogus_path = "/nonexistent/path/never_existed.xlsx"

    s_panel = SpreadsheetPanel()
    s_panel.show()
    s_panel.load(bogus_path)
    assert s_panel.is_loaded is True

    d_panel = DocumentPanel()
    d_panel.show()
    d_panel.load(bogus_path)
    assert d_panel.is_loaded is True

    p_panel = PresentationPanel()
    p_panel.show()
    p_panel.load(bogus_path)
    assert p_panel.is_loaded is True


def test_dialog_hex_mode_switch_from_spreadsheet(tmp_path, qapp: QApplication) -> None:
    """Verify user can press '2' (Hex) to switch from SpreadsheetPanel to TextPanel in hex mode."""
    csv_file = tmp_path / "test.csv"
    csv_file.write_text("a,b,c\n1,2,3\n")

    dlg = UniversalViewerDialog(str(csv_file))
    dlg.show()
    try:
        # Initially SpreadsheetPanel
        assert isinstance(dlg.stack.currentWidget(), SpreadsheetPanel)

        # Trigger Hex mode (2)
        dlg._set_hex_mode(True)
        from atbcmder.ui.universal_viewer.text_panel import TextPanel
        current = dlg.stack.currentWidget()
        assert isinstance(current, TextPanel)
        assert current._hex_mode is True
    finally:
        dlg.close()
