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

    from unittest.mock import patch
    from PySide6.QtGui import QWheelEvent, QKeyEvent
    from PySide6.QtCore import Qt, QPoint, QPointF, QCoreApplication, QEvent

    with patch.object(QCoreApplication, 'postEvent') as mock_post:
        wheel_event = QWheelEvent(
            QPointF(0, 0), QPointF(0, 0), QPoint(0, -120), QPoint(0, -120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False
        )
        QCoreApplication.sendEvent(panel.bookmark_view.viewport(), wheel_event)
        
        assert mock_post.called
        args, _ = mock_post.call_args
        target, posted_event = args
        assert target == panel.view.viewport()
        assert posted_event.type() == QEvent.Type.Wheel

    with patch.object(QCoreApplication, 'postEvent') as mock_post:
        key_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.NoModifier, "")
        QCoreApplication.sendEvent(panel.bookmark_view.viewport(), key_event)
        
        assert mock_post.called
        args, _ = mock_post.call_args
        target, posted_event = args
        assert target == panel.view.viewport()
        assert posted_event.type() == QEvent.Type.KeyPress
        assert posted_event.key() == Qt.Key.Key_PageDown

@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_resize_event_override(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)
    
    from unittest.mock import MagicMock
    from PySide6.QtPdfWidgets import QPdfView
    
    panel.view.setZoomMode = MagicMock()
    panel.view.zoomMode = MagicMock(return_value=QPdfView.ZoomMode.FitToWidth)
    
    from PySide6.QtGui import QResizeEvent
    from PySide6.QtCore import QSize
    
    event = QResizeEvent(QSize(800, 600), QSize(400, 300))
    panel.resizeEvent(event)
    
    assert panel.view.setZoomMode.call_count == 2
    panel.view.setZoomMode.assert_any_call(QPdfView.ZoomMode.Custom)
    panel.view.setZoomMode.assert_any_call(QPdfView.ZoomMode.FitToWidth)
