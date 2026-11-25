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


def test_pptx_navigation_footer_and_jump(tmp_path, qapp: QApplication) -> None:
    """Verify PresentationPanel footer navigation toolbar, spinbox, shortcuts, and cleanup."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    pptx_path = tmp_path / "three_slides.pptx"
    prs = Presentation()
    for i in range(1, 4):
        s = prs.slides.add_slide(prs.slide_layouts[0])
        s.shapes.title.text = f"Slide Title {i}"
    prs.save(str(pptx_path))

    panel = PresentationPanel()
    panel.load(str(pptx_path))
    assert panel.is_loaded is True

    # 1. Initial footer state
    assert panel._total_slides == 3
    assert panel._current_slide_idx == 1
    assert panel.slide_spin.maximum() == 3
    assert panel.slide_spin.value() == 1
    assert panel.total_lbl.text() == "/ 3"
    assert panel.prev_btn.isEnabled() is False
    assert panel.next_btn.isEnabled() is True
    assert "3 slides" in panel.info_lbl.text()

    # 2. Forward navigation
    panel.go_next_slide()
    assert panel._current_slide_idx == 2
    assert panel.slide_spin.value() == 2
    assert panel.prev_btn.isEnabled() is True
    assert panel.next_btn.isEnabled() is True

    # 3. Direct jump to last slide
    panel.jump_to_slide(3)
    assert panel._current_slide_idx == 3
    assert panel.slide_spin.value() == 3
    assert panel.prev_btn.isEnabled() is True
    assert panel.next_btn.isEnabled() is False

    # 4. Backward navigation
    panel.go_prev_slide()
    assert panel._current_slide_idx == 2
    assert panel.slide_spin.value() == 2

    # 5. Keyboard eventFilter (PageDown / PageUp)
    event_pagedown = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.NoModifier)
    handled = panel.eventFilter(panel.browser, event_pagedown)
    assert handled is True
    assert panel._current_slide_idx == 3

    event_pageup = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_PageUp, Qt.KeyboardModifier.NoModifier)
    handled = panel.eventFilter(panel.browser, event_pageup)
    assert handled is True
    assert panel._current_slide_idx == 2

    # 6. Cleanup resets state
    panel.cleanup()
    assert panel._current_slide_idx == 1
    assert panel._total_slides == 0
    assert panel.slide_spin.maximum() == 1
    assert panel.slide_spin.value() == 1
    assert panel.total_lbl.text() == "/ 1"
    assert panel.prev_btn.isEnabled() is False
    assert panel.next_btn.isEnabled() is False


def test_gongzuozongjie_pptx_if_exists(qapp: QApplication) -> None:
    """Verify that 工作总结.pptx loads all 26 slides with accurate titles and tables."""
    import os
    target_path = "/Volumes/NASPool/work/ATBCmderShow/document/工作总结.pptx"
    if not os.path.exists(target_path):
        pytest.skip("Test file 工作总结.pptx not present in local environment.")

    panel = PresentationPanel()
    panel.load(target_path)
    assert panel.is_loaded is True
    assert panel._total_slides == 26
    assert panel.slide_spin.maximum() == 26
    assert panel.total_lbl.text() == "/ 26"
    assert "26 slides" in panel.info_lbl.text()

    html = panel.browser.toHtml()
    assert "年中工作总结汇报" in html
    assert "目录" in html
    assert "上半年成果回顾" in html
    assert "挑战与问题分析" in html
    assert "工作经验与教训" in html
    assert "下半年工作计划" in html
    # Check table is present
    assert "<table" in html


def test_presentation_footer_controls_centered(qapp: QApplication) -> None:
    """Verify that slide navigation controls are strictly centered in PresentationFooter."""
    panel = PresentationPanel()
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


