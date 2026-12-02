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


def test_presentation_single_slide_16x9_outline_charts_and_smartart(tmp_path, qtbot) -> None:
    """Verify 16:9 single-slide mode, slide outline sidebar, and PPTX Charts + SmartArt extraction."""
    import zipfile
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    base_pptx = tmp_path / "base.pptx"
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = "Executive Overview"
    s2 = prs.slides.add_slide(prs.slide_layouts[0])
    s2.shapes.title.text = "Growth Metrics"
    prs.save(str(base_pptx))

    # Inject a Chart XML & SmartArt Data XML referenced from slide 2
    chart_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<c:chart><c:title><c:tx><c:rich><a:p><a:r><a:t>Quarterly ARR</a:t></a:r></a:p></c:rich></c:tx></c:title>'
        '<c:plotArea><c:barChart><c:ser>'
        '<c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>Revenue</c:v></c:pt></c:strCache></c:strRef></c:tx>'
        '<c:cat><c:strRef><c:strCache><c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt></c:strCache></c:strRef></c:cat>'
        '<c:val><c:numRef><c:numCache><c:pt idx="0"><c:v>120</c:v></c:pt><c:pt idx="1"><c:v>185</c:v></c:pt></c:numCache></c:numRef></c:val>'
        '</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>'
    )
    smartart_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<dgm:ptLst>'
        '<dgm:pt modelId="1" type="node"><dgm:t><a:p><a:r><a:t>Discover</a:t></a:r></a:p></dgm:t></dgm:pt>'
        '<dgm:pt modelId="2" type="node"><dgm:t><a:p><a:r><a:t>Deliver</a:t></a:r></a:p></dgm:t></dgm:pt>'
        '</dgm:ptLst></dgm:dataModel>'
    )

    rich_pptx = tmp_path / "charts_smartart.pptx"
    with zipfile.ZipFile(base_pptx, "r") as zin, zipfile.ZipFile(rich_pptx, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "ppt/slides/_rels/slide2.xml.rels":
                xml_str = data.decode("utf-8")
                rels = (
                    '<Relationship Id="rIdChart1" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" '
                    'Target="../charts/chart1.xml"/>'
                    '<Relationship Id="rIdDiag1" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/diagramData" '
                    'Target="../diagrams/data1.xml"/>'
                )
                data = xml_str.replace("</Relationships>", rels + "</Relationships>").encode("utf-8")
            elif item.filename == "[Content_Types].xml":
                xml_str = data.decode("utf-8")
                ovs = (
                    '<Override PartName="/ppt/charts/chart1.xml" '
                    'ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
                    '<Override PartName="/ppt/diagrams/data1.xml" '
                    'ContentType="application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml"/>'
                )
                data = xml_str.replace("</Types>", ovs + "</Types>").encode("utf-8")
            zout.writestr(item, data)
        zout.writestr("ppt/charts/chart1.xml", chart_xml)
        zout.writestr("ppt/diagrams/data1.xml", smartart_xml)

    panel = PresentationPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(rich_pptx))

    # Charts & SmartArt extracted into slide HTML
    body = panel._last_body_html or ""
    assert "Quarterly ARR" in body
    assert "Revenue" in body and "185" in body
    assert "Discover" in body and "Deliver" in body

    # Slide outline sidebar
    assert panel.slide_outline_list.count() == 2
    assert "Executive Overview" in panel.slide_outline_list.item(0).text()
    assert "Growth Metrics" in panel.slide_outline_list.item(1).text()

    # 16:9 single-slide presentation mode + keyboard arrows
    panel.set_single_slide_mode(True)
    assert "Executive Overview" in panel.browser.toPlainText()
    assert "Growth Metrics" not in panel.browser.toPlainText()

    right_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
    assert panel.eventFilter(panel.browser, right_ev) is True
    assert panel._current_slide_idx == 2
    assert "Growth Metrics" in panel.browser.toPlainText()
    assert "Executive Overview" not in panel.browser.toPlainText()

    left_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier)
    assert panel.eventFilter(panel.browser, left_ev) is True
    assert panel._current_slide_idx == 1

    # Clicking outline jumps directly to slide 2
    panel._on_outline_clicked(panel.slide_outline_list.item(1))
    assert panel._current_slide_idx == 2

    panel.retranslate_ui()
    panel.cleanup()


def test_odp_keynote_iwork_and_qlmanage_fallback(tmp_path, qtbot, monkeypatch) -> None:
    """Verify zero-dependency .odp parsing, .key iWork preview + cleanup, and qlmanage fallback."""
    import os
    import zipfile
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage
    from atbcmder.ui.universal_viewer import presentation_panel as pp_mod

    odp_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content '
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
        'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        '<office:body><office:presentation>'
        '<draw:page draw:name="page1">'
        '<draw:frame presentation:class="title"><draw:text-box><text:p>ODP Welcome</text:p></draw:text-box></draw:frame>'
        '<draw:frame><draw:text-box><text:p>OpenDocument slide body.</text:p></draw:text-box></draw:frame>'
        '<presentation:notes><draw:frame><draw:text-box><text:p>Speaker cue one.</text:p></draw:text-box></draw:frame></presentation:notes>'
        '</draw:page>'
        '<draw:page draw:name="page2">'
        '<draw:frame presentation:class="title"><draw:text-box><text:p>ODP Summary</text:p></draw:text-box></draw:frame>'
        '</draw:page>'
        '</office:presentation></office:body></office:document-content>'
    )
    odp_path = tmp_path / "deck.odp"
    with zipfile.ZipFile(odp_path, "w") as zf:
        zf.writestr("content.xml", odp_xml)

    panel = PresentationPanel()
    qtbot.addWidget(panel)
    panel.load(str(odp_path))
    assert panel._total_slides == 2
    assert panel.slide_outline_list.count() == 2
    plain = panel.browser.toPlainText()
    assert "ODP Welcome" in plain
    assert "OpenDocument slide body." in plain
    assert "Speaker cue one." in plain
    assert "ODP Summary" in plain

    # Apple Keynote (.key) synthetic package directory bundle
    img = QImage(32, 24, QImage.Format.Format_RGB32)
    img.fill(0xAA4422)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG")

    key_bundle = tmp_path / "talk.key"
    (key_bundle / "QuickLook").mkdir(parents=True)
    (key_bundle / "QuickLook" / "Preview.jpg").write_bytes(bytes(ba.data()))

    panel.load(str(key_bundle))
    assert panel.content_stack.currentWidget() is panel.ql_preview
    temp_dirs = list(panel.ql_preview._temp_dirs)
    assert len(temp_dirs) == 1 and os.path.isdir(temp_dirs[0])
    panel.cleanup()
    assert not os.path.exists(temp_dirs[0])

    # qlmanage fallback on .pptx when unavailable
    pptx_file = tmp_path / "ql_fallback.pptx"
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Fallback Slide"
    prs.save(str(pptx_file))
    panel.load(str(pptx_file))
    monkeypatch.setattr(pp_mod, "is_qlmanage_available", lambda: False)
    panel.toggle_quicklook_preview(True)
    assert panel.content_stack.currentWidget() is panel.browser
    assert not panel.quicklook_btn.isChecked()
    assert not panel.error_banner.isHidden()
    panel.cleanup()


