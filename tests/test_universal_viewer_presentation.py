"""Unit tests for PresentationPanel."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.util import Inches
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel


def test_pptx_slide_cards_parsing(tmp_path, qapp: QApplication) -> None:
    """Verify slide cards parsing for PPTX: title, shapes, and notes."""
    pptx_path = tmp_path / "test.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Quarterly Business Review"
    slide.placeholders[1].text = "Key achievements and roadmap"

    # Add presenter notes
    notes = slide.notes_slide
    notes.notes_text_frame.text = "Focus on Q3 revenue growth and new markets."

    # Add slide 2 with table
    slide2 = prs.slides.add_slide(prs.slide_layouts[5])
    slide2.shapes.title.text = "Financial Table"
    table_shape = slide2.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(2))
    table = table_shape.table
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Target"
    table.cell(1, 0).text = "ARR"
    table.cell(1, 1).text = "$10M"

    prs.save(str(pptx_path))

    panel = PresentationPanel()
    panel.load(str(pptx_path))
    assert panel.is_loaded is True

    html = panel.browser.toHtml()
    assert "Quarterly Business Review" in html
    assert "Key achievements and roadmap" in html
    assert "Focus on Q3 revenue growth" in html
    assert "Financial Table" in html
    assert "ARR" in html
    assert "$10M" in html


def test_empty_and_corrupt_pptx(tmp_path, qapp: QApplication) -> None:
    """Verify empty and corrupt PPTX files handle gracefully."""
    empty_file = tmp_path / "empty.pptx"
    empty_file.write_bytes(b"")

    panel = PresentationPanel()
    panel.show()
    panel.load(str(empty_file))
    assert panel.is_loaded is True
    assert not panel.error_banner.isHidden()

    corrupt_file = tmp_path / "corrupt.pptx"
    corrupt_file.write_bytes(b"PK\x03\x04corrupted-pptx-data")
    panel2 = PresentationPanel()
    panel2.show()
    panel2.load(str(corrupt_file))
    assert panel2.is_loaded is True
    assert not panel2.error_banner.isHidden()


def test_supported_extensions() -> None:
    """Verify supported extensions include .pptx and .ppt."""
    assert ".pptx" in PresentationPanel.SUPPORTED_EXTENSIONS
    assert ".ppt" in PresentationPanel.SUPPORTED_EXTENSIONS


def test_pptx_with_embedded_images(tmp_path, qapp: QApplication) -> None:
    """Verify that PPTX slides containing picture shapes render images properly."""
    import io
    from PySide6.QtGui import QImage
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice

    # Create dummy PNG
    img = QImage(30, 30, QImage.Format.Format_RGB32)
    img.fill(0x0000ff)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")

    img_path = tmp_path / "slide_img.png"
    img_path.write_bytes(ba.data())

    pptx_path = tmp_path / "img_test.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # Blank layout
    slide.shapes.add_picture(str(img_path), Inches(1), Inches(1), Inches(2), Inches(2))
    prs.save(str(pptx_path))

    panel = PresentationPanel()
    panel.load(str(pptx_path))
    assert panel.is_loaded is True

    html = panel.browser.toHtml()
    assert "data:image/png;base64" in html
    assert not panel.error_banner.isVisible()

