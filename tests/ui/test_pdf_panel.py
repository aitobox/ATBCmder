# tests/ui/test_pdf_panel.py
import pytest
from PySide6.QtWidgets import QApplication, QPushButton, QLineEdit
from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel, QTPDF_AVAILABLE

@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_panel_toolbar_layout(qtbot):
    panel = PdfPanel()
    qtbot.addWidget(panel)
    
    # Check new buttons exist
    assert hasattr(panel, 'toggle_bookmarks_btn')
    assert hasattr(panel, 'toggle_mode_btn')
    assert hasattr(panel, 'search_input')
    assert hasattr(panel, 'find_prev_btn')
    assert hasattr(panel, 'find_next_btn')
    
    # Check they are in the toolbar layout
    assert panel.toggle_bookmarks_btn.parent() == panel.toolbar_widget
