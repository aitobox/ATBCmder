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

