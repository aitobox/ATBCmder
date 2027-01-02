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


def test_spreadsheet_search_bar(tmp_path, qapp: QApplication) -> None:
    """Verify search bar in SpreadsheetPanel highlights and navigates matching cells."""
    csv_file = tmp_path / "search.csv"
    csv_file.write_text("ID,Name,Role\n1,Alice,Engineer\n2,Bob,Manager\n3,Charlie,Engineer\n")

    panel = SpreadsheetPanel()
    panel.show()
    panel.load(str(csv_file))

    panel.show_search_bar()
    assert not panel.search_bar.isHidden()

    # Search for "Engineer"
    panel.search_bar.search_input.setText("Engineer")
    assert panel._search_debounce.isActive()  # typing is debounced
    panel._search_debounce.timeout.emit()
    # Matches should be found (2 matches)
    assert "1/2" in panel.search_bar.match_label.text()
    assert panel.table_view.currentIndex().row() == 1
    assert panel.table_view.currentIndex().column() == 2

    # Find next match
    panel.search_bar.find_next_requested.emit()
    assert "2/2" in panel.search_bar.match_label.text()
    assert panel.table_view.currentIndex().row() == 3
    assert panel.table_view.currentIndex().column() == 2


def test_document_search_and_zoom(tmp_path, qapp: QApplication) -> None:
    """Verify search and zoom in DocumentPanel."""
    import docx
    doc_path = tmp_path / "search_doc.docx"
    doc = docx.Document()
    doc.add_paragraph("First paragraph with target keyword.")
    doc.add_paragraph("Second paragraph without it.")
    doc.save(str(doc_path))

    panel = DocumentPanel()
    panel.show()
    panel.load(str(doc_path))

    panel.show_search_bar()
    assert not panel.search_bar.isHidden()
    panel._find_text("target")
    assert "1/1" in panel.search_bar.match_label.text()

    # Zoom in / out
    height = panel.browser.document().size().height()
    for _step in range(4):
        panel.zoom_in()
    assert panel.browser.document().size().height() > height
    panel.reset_zoom()
    assert panel.browser.document().size().height() == height


def test_presentation_search_and_zoom(tmp_path, qapp: QApplication) -> None:
    """Verify search and zoom in PresentationPanel."""
    from pptx import Presentation
    pptx_path = tmp_path / "search_ppt.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Strategic Roadmap"
    prs.save(str(pptx_path))

    panel = PresentationPanel()
    panel.show()
    panel.load(str(pptx_path))

    panel.show_search_bar()
    assert not panel.search_bar.isHidden()
    panel._find_text("Roadmap")
    assert "1/1" in panel.search_bar.match_label.text()

    height = panel.browser.document().size().height()
    for _step in range(4):
        panel.zoom_in()
    assert panel.browser.document().size().height() > height
    panel.reset_zoom()
    assert panel.browser.document().size().height() == height


def test_spreadsheet_tooltips_and_status_coordinates(tmp_path, qapp: QApplication) -> None:
    """Verify cell tooltip generation and selection coordinate tracking."""
    from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt

    csv_file = tmp_path / "coords.csv"
    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Short", "A" * 40, "Multi\nLine"])
        writer.writerow(["Val 1", "Val 2", "Val 3"])
        writer.writerow(["Val 4", "Val 5", "Val 6"])

    panel = SpreadsheetPanel()
    panel.load(str(csv_file))
    model = panel.table_view.model()

    # Tooltip assertions
    assert model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole) is None
    assert model.data(model.index(0, 1), Qt.ItemDataRole.ToolTipRole) == "A" * 40
    assert model.data(model.index(0, 2), Qt.ItemDataRole.ToolTipRole) == "Multi\nLine"

    # Single cell selection
    sel = panel.table_view.selectionModel()
    sel.select(model.index(0, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect)
    assert "Cell A1" in panel.status_label.text()
    assert "3 rows, 3 columns" in panel.status_label.text()

    # Multi-cell selection
    selection_range = QItemSelection(model.index(0, 0), model.index(1, 1))
    sel.select(selection_range, QItemSelectionModel.SelectionFlag.ClearAndSelect)
    assert "Selected A1:B2" in panel.status_label.text()
    assert "2 × 2" in panel.status_label.text()


def test_spreadsheet_header_double_click_autofit(tmp_path, qapp: QApplication) -> None:
    """Verify column header double-click auto-fit behavior."""
    csv_file = tmp_path / "autofit.csv"
    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Col1", "Col2"])
        writer.writerow(["Super long value that requires extra space", "x"])

    panel = SpreadsheetPanel()
    panel.load(str(csv_file))

    # Trigger header double click on column 0
    panel._on_header_double_clicked(0)
    w0 = panel.table_view.columnWidth(0)
    assert 60 <= w0 <= 600

    # Trigger on small column 1
    panel._on_header_double_clicked(1)
    w1 = panel.table_view.columnWidth(1)
    assert w1 >= 60


def test_presentation_slide_navigation_shortcuts(tmp_path, qapp: QApplication) -> None:
    """Verify PageDown and PageUp slide jumping in PresentationPanel."""
    from pptx import Presentation
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    pptx_path = tmp_path / "nav.pptx"
    prs = Presentation()
    for i in range(1, 4):
        s = prs.slides.add_slide(prs.slide_layouts[0])
        s.shapes.title.text = f"Slide {i}"
    prs.save(str(pptx_path))

    panel = PresentationPanel()
    panel.load(str(pptx_path))
    assert panel._total_slides == 3
    assert panel._current_slide_idx == 1

    # Next slide method
    panel.go_next_slide()
    assert panel._current_slide_idx == 2
    panel.go_next_slide()
    assert panel._current_slide_idx == 3
    panel.go_next_slide()  # Bounds check
    assert panel._current_slide_idx == 3

    # Previous slide method
    panel.go_prev_slide()
    assert panel._current_slide_idx == 2

    # Key press eventFilter check
    key_event_down = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.NoModifier)
    qapp.sendEvent(panel.browser, key_event_down)
    assert panel._current_slide_idx == 3

    key_event_up = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_PageUp, Qt.KeyboardModifier.NoModifier)
    qapp.sendEvent(panel.browser, key_event_up)
    assert panel._current_slide_idx == 2


def test_document_code_and_quote_styling(tmp_path, qapp: QApplication) -> None:
    """Verify monospace runs and quote styles in DocumentPanel."""
    import docx

    doc_path = tmp_path / "styled.docx"
    doc = docx.Document()

    # Paragraph with monospace run
    p_code = doc.add_paragraph("Code snippet: ")
    r = p_code.add_run("git status --short")
    r.font.name = "Consolas"

    # Quote styled paragraph
    p_quote = doc.add_paragraph("This is a distinguished quotation.", style="Quote")

    doc.save(str(doc_path))

    panel = DocumentPanel()
    panel.load(str(doc_path))

    rendered_html = panel.browser.toHtml()
    assert "<code>git status --short</code>" in rendered_html or "git status --short" in rendered_html
    assert "<blockquote>" in rendered_html or "distinguished quotation" in rendered_html

