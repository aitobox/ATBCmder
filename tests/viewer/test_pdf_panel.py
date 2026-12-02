# tests/ui/test_pdf_panel.py
import pytest
import os
import tempfile
from unittest.mock import patch, MagicMock

from PySide6.QtCore import Qt, QPoint, QPointF, QCoreApplication, QEvent, QSize
from PySide6.QtGui import QWheelEvent, QKeyEvent, QResizeEvent, QImage
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtPdf import QPdfSearchModel, QPdfDocument

from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel, QTPDF_AVAILABLE
from atbcmder.ui.universal_viewer.pdf_thumbnail_list import PdfThumbnailList
from atbcmder.ui.universal_viewer.pdf_password_dialog import PdfPasswordDialog
from atbcmder.ui.universal_viewer.pdf_properties_dialog import (
    PdfPropertiesDialog, _format_size, _format_page_size
)
from atbcmder.core.config import Config


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_panel_toolbar_layout(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)

    # Check buttons and controls exist
    assert hasattr(panel, 'toggle_bookmarks_btn')
    assert hasattr(panel, 'toggle_dual_btn')
    assert hasattr(panel, 'toggle_page_mode_btn')
    assert hasattr(panel, 'rotate_btn')
    assert hasattr(panel, 'theme_combo')
    assert hasattr(panel, 'zoom_combo')
    assert hasattr(panel, 'zoom_slider')
    assert hasattr(panel, 'search_input')
    assert hasattr(panel, 'find_prev_btn')
    assert hasattr(panel, 'find_next_btn')
    assert hasattr(panel, 'props_btn')

    assert panel.toggle_bookmarks_btn.parent() == panel.toolbar_widget
    # Navigation buttons use monochrome Lucide icons instead of raw glyphs.
    for btn in (panel.history_back_btn, panel.prev_btn, panel.next_btn, panel.history_forward_btn):
        assert btn.text() == ""
        assert not btn.icon().isNull()
    for nav_btn in (
        panel.history_back_btn,
        panel.prev_btn,
        panel.next_btn,
        panel.history_forward_btn,
    ):
        assert "padding: 2px 4px;" in nav_btn.styleSheet()
    assert panel.theme_combo.focusPolicy() == Qt.FocusPolicy.ClickFocus


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_panel_search_model(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)
    assert hasattr(panel, 'search_model')
    assert isinstance(panel.search_model, QPdfSearchModel)
    assert panel.search_model.document() == panel.doc


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_bookmark_scroll_forwarding(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)
    assert hasattr(panel, 'eventFilter')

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

    panel.view.setZoomMode = MagicMock()
    panel.view.zoomMode = MagicMock(return_value=QPdfView.ZoomMode.FitToWidth)

    event = QResizeEvent(QSize(800, 600), QSize(400, 300))
    panel.resizeEvent(event)

    assert panel.view.setZoomMode.call_count == 2
    panel.view.setZoomMode.assert_any_call(QPdfView.ZoomMode.Custom)
    panel.view.setZoomMode.assert_any_call(QPdfView.ZoomMode.FitToWidth)


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_panel_sidebar_tabs(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)

    assert hasattr(panel, 'sidebar_stack')
    assert hasattr(panel, 'thumbnail_list')
    assert hasattr(panel, 'search_results_list')

    # Toggle sidebar
    assert panel.sidebar_widget.isHidden()
    panel.toggle_bookmarks_btn.setChecked(True)
    panel._toggle_sidebar()
    assert not panel.sidebar_widget.isHidden()

    # Switch tabs
    panel.btn_tab_thumbnails.click()
    assert panel.sidebar_stack.currentIndex() == 1

    panel.btn_tab_search.click()
    assert panel.sidebar_stack.currentIndex() == 2

    panel.btn_tab_bookmarks.click()
    assert panel.sidebar_stack.currentIndex() == 0


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_thumbnail_list(qtbot) -> None:
    thumb_list = PdfThumbnailList()
    qtbot.addWidget(thumb_list)

    # Mock doc
    mock_doc = MagicMock()
    mock_doc.pageCount.return_value = 3
    mock_doc.pagePointSize.return_value = QSize(595, 842)
    mock_doc.render.return_value = QImage(130, 170, QImage.Format.Format_RGB32)

    thumb_list.setDocument(mock_doc)
    assert thumb_list.count() == 3

    # Test setCurrentPage
    thumb_list.setCurrentPage(1)
    assert thumb_list.currentRow() == 1

    # Test click emits signal
    with qtbot.waitSignal(thumb_list.pageSelected, timeout=1000) as blocker:
        thumb_list.itemClicked.emit(thumb_list.item(2))
    assert blocker.args == [2]


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_search_functionality(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)

    # Show search bar
    panel.show_search_bar()
    assert not panel.search_bar_widget.isHidden()
    assert panel.search_btn.isChecked()

    # Hide search bar
    panel.hide_search_bar()
    assert panel.search_bar_widget.isHidden()
    assert not panel.search_btn.isChecked()

    # Mock search model results
    panel.search_model.count = MagicMock(return_value=5)
    mock_link = MagicMock()
    mock_link.isValid.return_value = True
    mock_link.page.return_value = 0
    mock_link.contextBefore.return_value = "hello "
    mock_link.contextAfter.return_value = " world"
    mock_link.location.return_value = QPointF(100, 200)
    panel.search_model.resultAtIndex = MagicMock(return_value=mock_link)

    # Search trigger
    panel.search_input.setText("test")
    panel._on_search_count_changed()

    assert panel.find_prev_btn.isEnabled()
    assert panel.find_next_btn.isEnabled()
    assert panel.search_results_list.count() == 5

    # Find next / prev cycling
    panel.find_next()
    assert panel._search_current_index == 0
    assert panel.search_count_lbl.text() == "[1 / 5]"

    panel.find_next()
    assert panel._search_current_index == 1
    assert panel.search_count_lbl.text() == "[2 / 5]"

    panel.find_prev()
    assert panel._search_current_index == 0


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_zoom_and_rotation(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)

    initial_zoom = panel.view.zoomFactor()

    # Zoom in
    panel.zoom_in()
    assert panel.view.zoomFactor() > initial_zoom

    # Zoom out
    panel.zoom_out()
    panel.zoom_out()
    assert panel.view.zoomFactor() < initial_zoom

    # Zoom reset
    panel.zoom_reset()
    assert panel.view.zoomMode() == QPdfView.ZoomMode.FitToWidth

    # Rotation
    assert panel._rotation_angle == 0
    panel.rotate_clockwise()
    assert panel._rotation_angle == 90
    panel.rotate_clockwise()
    assert panel._rotation_angle == 180
    panel.rotate_counter_clockwise()
    assert panel._rotation_angle == 90


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_color_themes(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)

    # Sepia
    panel.set_theme("sepia")
    assert panel._current_theme == "sepia"
    assert panel.view.viewport().graphicsEffect() is not None

    # Night
    panel.set_theme("night")
    assert panel._current_theme == "night"
    assert panel.view.viewport().graphicsEffect() is not None

    # Verify actual rendering execution does not throw
    from PySide6.QtGui import QPixmap
    test_pix = QPixmap(100, 100)
    panel.view.viewport().render(test_pix)

    # Normal
    panel.set_theme("normal")
    assert panel._current_theme == "normal"
    assert panel.view.viewport().graphicsEffect() is None


def test_pdf_password_dialog(qtbot) -> None:
    dlg = PdfPasswordDialog(filename="secret.pdf")
    qtbot.addWidget(dlg)

    assert "secret.pdf" in dlg.prompt_label.text()
    assert dlg.password_input.echoMode() == dlg.password_input.EchoMode.Password

    # Show/hide password
    dlg.toggle_echo_btn.setChecked(True)
    dlg._toggle_echo_mode()
    assert dlg.password_input.echoMode() == dlg.password_input.EchoMode.Normal

    # Enter password
    dlg.password_input.setText("my_pass_123")
    assert dlg.get_password() == "my_pass_123"

    # Show error
    dlg.show_error("Invalid pass")
    assert not dlg.error_label.isHidden()
    assert dlg.error_label.text() == "Invalid pass"


def test_pdf_properties_helpers() -> None:
    # Size formatting helper
    assert "500" in _format_size(500)
    assert "2048" in _format_size(2048) or "2.0" in _format_size(2048)
    assert "5" in _format_size(5 * 1024 * 1024)

    # Page size formatting helper
    a4_size = QSize(595, 842)
    res = _format_page_size(a4_size)
    assert "A4" in res
    assert "297" in res


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_reading_state_persistence(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)
    panel.filepath = "/dummy/test.pdf"

    # Mock page and doc pageCount
    panel.doc.pageCount = MagicMock(return_value=10)
    panel.nav.currentPage = MagicMock(return_value=4)
    panel._current_theme = "sepia"
    panel.toggle_bookmarks_btn.setChecked(True)

    panel._save_reading_state()

    key = panel._get_doc_key()
    saved = Config().get("viewer", key, default={}) or {}
    assert saved.get("page") == 4
    assert saved.get("theme") == "sepia"
    assert saved.get("sidebar_visible") is True


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_retranslate_ui(qtbot) -> None:
    panel = PdfPanel()
    qtbot.addWidget(panel)
    # Ensure retranslate does not throw
    panel.retranslate_ui()
    assert panel.toggle_bookmarks_btn.text() != ""
    assert panel.theme_combo.count() == 3


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_keyboard_navigation_and_escape(qtbot) -> None:
    from PySide6.QtWidgets import QComboBox
    panel = PdfPanel()
    qtbot.addWidget(panel)

    assert panel.zoom_combo.insertPolicy() == QComboBox.InsertPolicy.NoInsert
    assert panel.zoom_combo.currentIndex() == panel.zoom_combo.findText(panel.zoom_combo.currentText())

    # Esc inside search_input closes search bar
    panel.show_search_bar()
    assert not panel.search_bar_widget.isHidden()
    esc_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier, "")
    QCoreApplication.sendEvent(panel.search_input, esc_event)
    assert panel.search_bar_widget.isHidden()

    # Left/Right arrow keys navigate pages when horizontal scrollbar has no range
    panel.doc.pageCount = MagicMock(return_value=5)
    panel.nav.currentPage = MagicMock(return_value=1)
    panel.nav.jump = MagicMock()

    right_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier, "")
    QCoreApplication.sendEvent(panel.view, right_event)
    panel.nav.jump.assert_called_with(2, QPointF(), panel.nav.currentZoom())

    left_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier, "")
    QCoreApplication.sendEvent(panel.view, left_event)
    panel.nav.jump.assert_called_with(0, QPointF(), panel.nav.currentZoom())


def _create_real_pdf(path: str, pages: list[str]) -> None:
    """Create a real multi-page PDF file using Qt's native QPdfWriter."""
    from PySide6.QtGui import QPdfWriter, QPainter, QFont
    from PySide6.QtCore import QRect

    writer = QPdfWriter(path)
    painter = QPainter(writer)
    painter.setFont(QFont("Helvetica", 18))
    for i, text in enumerate(pages):
        if i > 0:
            writer.newPage()
        painter.drawText(QRect(100, 100, 4000, 1000), Qt.AlignmentFlag.AlignLeft, text)
    painter.end()


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_selection_copy_links_export_and_rotation(tmp_path, qtbot, monkeypatch) -> None:
    from PySide6.QtCore import QRectF, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication

    pdf_path = tmp_path / "real.pdf"
    _create_real_pdf(str(pdf_path), ["Hello Selection World", "Second Page Text"])

    panel = PdfPanel()
    qtbot.addWidget(panel)
    panel.resize(640, 480)
    panel.load(str(pdf_path))
    assert panel.doc.pageCount() == 2

    # 1. Text selection & Cmd+C copy
    fake_sel = MagicMock()
    fake_sel.isValid.return_value = True
    fake_sel.text.return_value = "Hello Selection"
    fake_sel.bounds.return_value = [QRectF(10, 10, 120, 20)]
    monkeypatch.setattr(panel.doc, "getSelection", lambda page, p1, p2: fake_sel)

    selected = panel.select_text_range(panel.view, 0, QPointF(10, 10), QPointF(130, 25))
    assert selected == "Hello Selection"
    assert panel.copy_selection() is True
    assert QApplication.clipboard().text() == "Hello Selection"

    # 2. Clickable links (internal page link + external https link)
    internal_link = MagicMock()
    internal_link.isValid.return_value = True
    internal_link.url.return_value = QUrl()
    internal_link.page.return_value = 1
    internal_link.location.return_value = QPointF(0, 0)
    internal_link.zoom.return_value = 0.0
    monkeypatch.setattr(panel.link_model, "linkAt", lambda _pt: internal_link)
    panel.nav.jump = MagicMock()
    assert panel.activate_link_at(0, QPointF(20, 20)) is True
    panel.nav.jump.assert_called_once()
    assert panel.nav.jump.call_args[0][0] == 1

    ext_link = MagicMock()
    ext_link.isValid.return_value = True
    ext_link.url.return_value = QUrl("https://example.com/pdf-guide")
    ext_link.page.return_value = -1
    monkeypatch.setattr(panel.link_model, "linkAt", lambda _pt: ext_link)
    opened_urls: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened_urls.append(u) or True)
    assert panel.activate_link_at(0, QPointF(20, 20)) is True
    assert opened_urls == [QUrl("https://example.com/pdf-guide")]

    # 3. Rotation switches to DPR-aware rotated view and back at 0°
    panel.rotate_clockwise()
    assert panel._rotation_angle == 90
    assert panel.view_stack.currentWidget() is panel.rotated_scroll
    assert not panel.rotated_left_lbl.pixmap().isNull()
    panel.rotate_counter_clockwise()
    assert panel._rotation_angle == 0
    assert panel.view_stack.currentWidget() is panel.views_container

    # 4. Export PNG & Export Text
    png_out = tmp_path / "page1.png"
    txt_out = tmp_path / "page1.txt"
    assert panel.export_current_page_png(str(png_out)) is True
    assert png_out.exists() and png_out.stat().st_size > 100
    assert panel.export_current_page_text(str(txt_out)) is True
    assert "Hello Selection World" in txt_out.read_text(encoding="utf-8")

    panel.cleanup()


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_pdf_dpr_dark_mode_dual_spread_lru_and_async_thumbnails(tmp_path, qtbot) -> None:
    from atbcmder.ui.universal_viewer.pdf_helpers import (
        compute_dual_spread,
        invert_qimage_dpr_aware,
        prune_pdf_state_entries,
        print_pdf_document,
    )

    # 1. DPR-aware image inversion preserves devicePixelRatio=2.0
    img = QImage(20, 20, QImage.Format.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    img.setDevicePixelRatio(2.0)
    inverted = invert_qimage_dpr_aware(img)
    assert inverted.devicePixelRatio() == pytest.approx(2.0)
    assert inverted.pixelColor(5, 5).red() == 0

    # 2. Dual spread cover-page offset & blank trailing page
    assert compute_dual_spread(0, 3, cover_offset=False) == (0, 1)
    assert compute_dual_spread(2, 3, cover_offset=False) == (2, None)
    assert compute_dual_spread(0, 3, cover_offset=True) == (0, None)
    assert compute_dual_spread(1, 3, cover_offset=True) == (1, 2)
    assert compute_dual_spread(3, 4, cover_offset=True) == (3, None)

    pdf_path = tmp_path / "three_pages.pdf"
    _create_real_pdf(str(pdf_path), ["Cover Page", "Page Two", "Page Three"])

    panel = PdfPanel()
    qtbot.addWidget(panel)
    panel.resize(700, 500)
    panel.show()
    panel.load(str(pdf_path))

    # Enable single-page + dual view + cover offset: page 0 is solo -> right slot blank
    panel.toggle_page_mode_btn.setChecked(True)
    panel._toggle_page_mode()
    panel.toggle_dual_btn.setChecked(True)
    panel._toggle_dual_mode()
    panel.set_dual_cover_offset(True)
    assert panel.view_right.isHidden()
    assert not panel.view_right_blank.isHidden()

    # Jump to page 1 (pair 1,2): right slot visible
    panel.nav.jump(1, QPointF(), panel.nav.currentZoom())
    panel._sync_pages()
    assert not panel.view_right.isHidden()
    assert panel.view_right_blank.isHidden()

    # Disable cover offset & jump to last unpaired page 2: right slot blank
    panel.set_dual_cover_offset(False)
    panel.nav.jump(2, QPointF(), panel.nav.currentZoom())
    panel._sync_pages()
    assert panel.view_right.isHidden()
    assert not panel.view_right_blank.isHidden()

    # 3. Off-thread Retina thumbnail worker renders real PDF asynchronously
    panel.toggle_bookmarks_btn.setChecked(True)
    panel._toggle_sidebar()
    panel.btn_tab_thumbnails.click()
    qtbot.waitUntil(lambda: len(panel.thumbnail_list._cache) > 0, timeout=4000)
    assert 0 in panel.thumbnail_list._cache

    # 4. Native QPrinter print helper renders to PDF printer without error
    from PySide6.QtPrintSupport import QPrinter
    out_printed = tmp_path / "printed.pdf"
    printer = QPrinter(QPrinter.PrinterMode.ScreenResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(out_printed))
    assert print_pdf_document(panel.doc, printer, rotation_angle=90) is True
    assert out_printed.exists() and out_printed.stat().st_size > 0

    # 5. 100-entry LRU cap on pdf_state_* config keys
    cfg = Config()
    with cfg._lock:
        viewer_cfg = cfg._data.setdefault("viewer", {})
        for i in range(115):
            viewer_cfg[f"pdf_state_lru_test_{i:03d}"] = {"page": i, "last_accessed": float(1000 + i)}
    removed = prune_pdf_state_entries(cfg, max_entries=100)
    assert len(removed) >= 15
    with cfg._lock:
        remaining = [k for k in cfg._data["viewer"] if k.startswith("pdf_state_")]
        assert len(remaining) <= 100
        # Oldest entry evicted, newest retained
        assert "pdf_state_lru_test_000" not in cfg._data["viewer"]
        assert "pdf_state_lru_test_114" in cfg._data["viewer"]
        for k in list(cfg._data["viewer"]):
            if k.startswith("pdf_state_lru_test_"):
                del cfg._data["viewer"][k]

    panel.cleanup()
