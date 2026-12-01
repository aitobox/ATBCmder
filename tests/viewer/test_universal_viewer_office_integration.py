"""Integration tests verifying office document panels in UniversalViewerDialog and QuickViewContainer."""
from __future__ import annotations

from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_extension

import os
import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel
from atbcmder.ui.quick_view_panel import QuickViewContainer


def test_dialog_panel_routing(qapp: QApplication) -> None:
    """Verify UniversalViewerDialog routes office extensions to correct panels."""
    assert panel_class_for_extension(".csv") == SpreadsheetPanel
    assert panel_class_for_extension(".tsv") == SpreadsheetPanel
    assert panel_class_for_extension(".xlsx") == SpreadsheetPanel
    assert panel_class_for_extension(".xls") == SpreadsheetPanel

    assert panel_class_for_extension(".docx") == DocumentPanel
    assert panel_class_for_extension(".doc") == DocumentPanel
    assert panel_class_for_extension(".rtf") == DocumentPanel
    assert panel_class_for_extension(".odt") == DocumentPanel

    assert panel_class_for_extension(".pptx") == PresentationPanel
    assert panel_class_for_extension(".ppt") == PresentationPanel


def test_quick_view_panel_routing(tmp_path, qapp: QApplication) -> None:
    """Verify QuickViewContainer creates appropriate panels for office files."""
    csv_f = tmp_path / "test.csv"
    csv_f.write_text("a,b\n1,2")
    docx_f = tmp_path / "test.docx"
    docx_f.write_bytes(b"PK\x03\x04")
    pptx_f = tmp_path / "test.pptx"
    pptx_f.write_bytes(b"PK\x03\x04")

    qc = QuickViewContainer()
    try:
        panel_csv = qc._create_viewer_panel(".csv", str(csv_f))
        assert isinstance(panel_csv, SpreadsheetPanel)

        panel_docx = qc._create_viewer_panel(".docx", str(docx_f))
        assert isinstance(panel_docx, DocumentPanel)

        panel_pptx = qc._create_viewer_panel(".pptx", str(pptx_f))
        assert isinstance(panel_pptx, PresentationPanel)
    finally:
        qc.cleanup()
        qc.close()


def test_dialog_opens_csv(tmp_path, qapp: QApplication) -> None:
    """Verify UniversalViewerDialog can open a CSV file and mount SpreadsheetPanel."""
    csv_f = tmp_path / "data.csv"
    csv_f.write_text("Col1,Col2\nVal1,Val2\n")

    dlg = UniversalViewerDialog(str(csv_f))
    dlg.show()
    try:
        current_panel = dlg.stack.currentWidget()
        assert isinstance(current_panel, SpreadsheetPanel)
        assert current_panel.is_loaded is True
    finally:
        dlg.close()
