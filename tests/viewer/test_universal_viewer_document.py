"""Unit tests for DocumentPanel."""
from __future__ import annotations

import os
import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.document_panel import DocumentPanel


def test_docx_structured_parsing(tmp_path, qapp: QApplication) -> None:
    """Verify structured parsing of DOCX: headings, paragraphs, and tables."""
    import docx

    doc_path = tmp_path / "test.docx"
    doc = docx.Document()
    doc.add_heading("Document Title", level=0)
    doc.add_heading("Section 1", level=1)
    p = doc.add_paragraph("This is ")
    p.add_run("bold text").bold = True
    p.add_run(" and normal text.")

    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Header A"
    table.cell(0, 1).text = "Header B"
    table.cell(1, 0).text = "Val 1"
    table.cell(1, 1).text = "Val 2"
    doc.save(str(doc_path))

    panel = DocumentPanel()
    panel.load(str(doc_path))
    assert panel.is_loaded is True

    html = panel.browser.toHtml()
    assert "Document Title" in html
    assert "Section 1" in html
    assert "bold text" in html
    assert "Header A" in html
    assert "Val 1" in html


def test_empty_and_corrupted_docx(tmp_path, qapp: QApplication) -> None:
    """Verify empty and corrupted docx files do not crash."""
    empty_file = tmp_path / "empty.docx"
    empty_file.write_bytes(b"")

    panel = DocumentPanel()
    panel.show()
    panel.load(str(empty_file))
    assert panel.is_loaded is True
    assert not panel.error_banner.isHidden()

    corrupt_file = tmp_path / "corrupt.docx"
    corrupt_file.write_bytes(b"PK\x03\x04bad-archive-header")
    panel2 = DocumentPanel()
    panel2.show()
    panel2.load(str(corrupt_file))
    assert panel2.is_loaded is True
    assert not panel2.error_banner.isHidden()


def test_supported_extensions() -> None:
    """Verify supported extensions include .docx, .doc, .rtf, .odt."""
    panel_cls = DocumentPanel
    assert ".docx" in panel_cls.SUPPORTED_EXTENSIONS
    assert ".doc" in panel_cls.SUPPORTED_EXTENSIONS
    assert ".rtf" in panel_cls.SUPPORTED_EXTENSIONS
    assert ".odt" in panel_cls.SUPPORTED_EXTENSIONS


def test_docx_with_embedded_images(tmp_path, qapp: QApplication) -> None:
    """Verify that DOCX files with embedded images (and empty text paragraphs) render properly."""
    import io
    import docx
    from PySide6.QtGui import QImage
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice

    # Create dummy PNG
    img = QImage(40, 40, QImage.Format.Format_RGB32)
    img.fill(0x00ff00)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")

    doc_path = tmp_path / "picture_doc.docx"
    doc = docx.Document()
    p = doc.add_paragraph()  # Empty text paragraph with just an image
    r = p.add_run()
    r.add_picture(io.BytesIO(ba.data()))
    doc.save(str(doc_path))

    panel = DocumentPanel()
    panel.load(str(doc_path))
    assert panel.is_loaded is True

    html = panel.browser.toHtml()
    assert "data:image/png;base64" in html
    assert not panel.error_banner.isVisible()


def test_docx_pagination_and_footer(tmp_path, qapp: QApplication) -> None:
    """Verify DocumentPanel pagination, page jumping, footer controls, and shortcuts."""
    import docx
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    doc_path = tmp_path / "multipage.docx"
    doc = docx.Document()
    doc.add_heading("Section 1", level=1)
    doc.add_paragraph("Content on page 1.")
    doc.add_page_break()
    doc.add_heading("Section 2", level=1)
    doc.add_paragraph("Content on page 2.")
    doc.add_page_break()
    doc.add_heading("Section 3", level=1)
    doc.add_paragraph("Content on page 3.")
    doc.save(str(doc_path))

    panel = DocumentPanel()
    panel.load(str(doc_path))
    assert panel.is_loaded is True

    # 1. Total pages and initial footer state
    assert panel._total_pages == 3
    assert panel._current_page == 1
    assert panel.page_spin.maximum() == 3
    assert panel.page_spin.value() == 1
    assert panel.total_lbl.text() == "/ 3"
    assert panel.prev_btn.isEnabled() is False
    assert panel.next_btn.isEnabled() is True
    assert "3 pages" in panel.info_lbl.text()

    # 2. Forward navigation
    panel.go_next_page()
    assert panel._current_page == 2
    assert panel.page_spin.value() == 2
    assert panel.prev_btn.isEnabled() is True
    assert panel.next_btn.isEnabled() is True

    # 3. Direct jump to last page
    panel.jump_to_page(3)
    assert panel._current_page == 3
    assert panel.page_spin.value() == 3
    assert panel.prev_btn.isEnabled() is True
    assert panel.next_btn.isEnabled() is False

    # 4. Backward navigation
    panel.go_prev_page()
    assert panel._current_page == 2
    assert panel.page_spin.value() == 2

    # 5. Keyboard eventFilter (PageDown / PageUp)
    event_pagedown = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.NoModifier)
    handled = panel.eventFilter(panel.browser, event_pagedown)
    assert handled is True
    assert panel._current_page == 3

    event_pageup = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_PageUp, Qt.KeyboardModifier.NoModifier)
    handled = panel.eventFilter(panel.browser, event_pageup)
    assert handled is True
    assert panel._current_page == 2

    # 6. Cleanup resets state
    panel.cleanup()
    assert panel._current_page == 1
    assert panel._total_pages == 1
    assert panel.page_spin.maximum() == 1
    assert panel.page_spin.value() == 1
    assert panel.total_lbl.text() == "/ 1"
    assert panel.prev_btn.isEnabled() is False
    assert panel.next_btn.isEnabled() is False


def test_huahuadie_docx_pagination_if_exists(qapp: QApplication) -> None:
    """Verify that 花蝴蝶.docx (picture book) paginates into exactly 6 pages."""
    target_path = "/Users/brainzhang/Documents/邻居小朋友/花蝴蝶/花蝴蝶.docx"
    if not os.path.exists(target_path):
        pytest.skip("Test file 花蝴蝶.docx not present in local environment.")

    panel = DocumentPanel()
    panel.load(target_path)
    assert panel.is_loaded is True
    assert panel._total_pages == 6
    assert panel.page_spin.maximum() == 6
    assert panel.total_lbl.text() == "/ 6"
    assert "6 pages" in panel.info_lbl.text()
    assert len(panel._page_start_blocks) == 6


def test_document_footer_controls_centered(qapp: QApplication) -> None:
    """Verify that pagination controls are strictly centered in DocumentFooter."""
    panel = DocumentPanel()
    panel.resize(800, 600)
    panel.show()
    qapp.processEvents()

    footer = panel.footer_widget
    assert hasattr(footer, "center_box")
    cx = footer.center_box.geometry().center().x()
    expected = footer.width() // 2
    assert abs(cx - expected) <= 1

    for width in [640, 960, 1280]:
        panel.resize(width, 600)
        footer.resize(width, 32)
        footer.do_layout()
        cx = footer.center_box.geometry().center().x()
        expected = width // 2
        assert abs(cx - expected) <= 1


