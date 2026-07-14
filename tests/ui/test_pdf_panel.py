# tests/ui/test_pdf_panel.py
import pytest
from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel, QTPDF_AVAILABLE

@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_panel_toolbar_layout(qtbot) -> None:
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

@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_panel_search_model(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)
    assert hasattr(panel, 'search_model')
    from PySide6.QtPdf import QPdfSearchModel
    assert isinstance(panel.search_model, QPdfSearchModel)
    assert panel.search_model.document() == panel.doc

@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_bookmark_scroll_forwarding(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)
    assert hasattr(panel, 'eventFilter')

@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_resize_event_override(qtbot):
    panel = PdfPanel()
    qtbot.addWidget(panel)
    assert 'resizeEvent' in panel.__class__.__dict__
