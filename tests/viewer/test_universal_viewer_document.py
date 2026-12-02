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


def _sample_jpg_bytes() -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage

    img = QImage(32, 24, QImage.Format.Format_RGB32)
    img.fill(0x3388CC)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG")
    return bytes(ba.data())


def test_docx_merged_cells_footnotes_heading_outline_and_async_load(tmp_path, qtbot) -> None:
    """Verify DOCX gridSpan/vMerge tables, footnotes.xml, heading outline, and async parsing."""
    import zipfile
    import docx
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc_path = tmp_path / "complex.docx"
    doc = docx.Document()
    doc.add_heading("Main Document Title", level=0)
    doc.add_heading("Chapter One", level=1)
    doc.add_heading("Subsection 1.1", level=2)

    p = doc.add_paragraph("Claim with footnote")
    r = p.add_run()
    fn_ref = OxmlElement("w:footnoteReference")
    fn_ref.set(qn("w:id"), "1")
    r._r.append(fn_ref)

    # Table with both horizontal merge (gridSpan) and vertical merge (vMerge)
    tbl = doc.add_table(rows=3, cols=3)
    tbl.cell(0, 0).merge(tbl.cell(0, 1))
    tbl.cell(0, 0).text = "Merged Header"
    tbl.cell(0, 2).text = "Col C"
    tbl.cell(1, 0).merge(tbl.cell(2, 0))
    tbl.cell(1, 0).text = "Vertical Span"
    tbl.cell(1, 1).text = "R1C1"
    tbl.cell(1, 2).text = "R1C2"
    tbl.cell(2, 1).text = "R2C1"
    tbl.cell(2, 2).text = "R2C2"
    doc.save(str(doc_path))

    # Inject word/footnotes.xml and relationship into the saved DOCX ZIP
    footnotes_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        '<w:footnote w:id="1"><w:p><w:r><w:t>Verified footnote citation text.</w:t></w:r></w:p></w:footnote>'
        '</w:footnotes>'
    )
    patched_path = tmp_path / "complex_with_fn.docx"
    with zipfile.ZipFile(doc_path, "r") as zin, zipfile.ZipFile(patched_path, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/_rels/document.xml.rels":
                xml_str = data.decode("utf-8")
                rel_tag = (
                    '<Relationship Id="rIdFn99" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" '
                    'Target="footnotes.xml"/>'
                )
                data = xml_str.replace("</Relationships>", rel_tag + "</Relationships>").encode("utf-8")
            elif item.filename == "[Content_Types].xml":
                xml_str = data.decode("utf-8")
                ov = (
                    '<Override PartName="/word/footnotes.xml" '
                    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
                )
                data = xml_str.replace("</Types>", ov + "</Types>").encode("utf-8")
            zout.writestr(item, data)
        zout.writestr("word/footnotes.xml", footnotes_xml)

    panel = DocumentPanel()
    qtbot.addWidget(panel)
    panel.show()

    # Load asynchronously via QRunnable on QThreadPool
    panel.load(str(patched_path), async_load=True)
    qtbot.waitUntil(lambda: "Verified footnote citation text." in panel.browser.toPlainText(), timeout=4000)

    joined_html = "".join(panel._last_pages)
    assert 'colspan="2"' in joined_html
    assert 'rowspan="2"' in joined_html
    assert 'href="#fn_1"' in joined_html
    assert "Verified footnote citation text." in joined_html

    # Heading outline sidebar populated with H1-H3 headings
    assert panel.outline_list.count() == 3
    assert "Main Document Title" in panel.outline_list.item(0).text()
    assert "Chapter One" in panel.outline_list.item(1).text()
    assert "Subsection 1.1" in panel.outline_list.item(2).text()

    panel.outline_btn.setChecked(True)
    panel._toggle_outline_sidebar()
    assert not panel.outline_list.isHidden()
    panel._on_outline_item_clicked(panel.outline_list.item(2))

    panel.retranslate_ui()
    panel.cleanup()


def test_pages_iwork_zip_bundle_and_qlmanage_fallback(tmp_path, qtbot, monkeypatch) -> None:
    """Verify .pages ZIP archive & macOS bundle previews, temp cleanup, and qlmanage fallback."""
    import zipfile
    from atbcmder.ui.universal_viewer import document_panel as dp_mod

    jpg_bytes = _sample_jpg_bytes()

    # 1. Single-file ZIP .pages archive
    zip_pages = tmp_path / "letter.pages"
    with zipfile.ZipFile(zip_pages, "w") as zf:
        zf.writestr("QuickLook/Preview.jpg", jpg_bytes)

    panel = DocumentPanel()
    qtbot.addWidget(panel)
    panel.load(str(zip_pages))
    assert panel.content_stack.currentWidget() is panel.ql_preview
    temp_dirs = list(panel.ql_preview._temp_dirs)
    assert len(temp_dirs) == 1 and os.path.isdir(temp_dirs[0])

    # Cleanup removes temp directory cleanly
    panel.cleanup()
    assert not os.path.exists(temp_dirs[0])

    # 2. macOS package directory .pages bundle
    bundle_pages = tmp_path / "report_bundle.pages"
    ql_dir = bundle_pages / "QuickLook"
    ql_dir.mkdir(parents=True)
    (ql_dir / "Thumbnail.jpg").write_bytes(jpg_bytes)

    panel.load(str(bundle_pages))
    assert panel.content_stack.currentWidget() is panel.ql_preview
    bundle_temps = list(panel.ql_preview._temp_dirs)
    assert len(bundle_temps) == 1 and os.path.isdir(bundle_temps[0])
    panel.cleanup()
    assert not os.path.exists(bundle_temps[0])

    # 3. Optional qlmanage fallback when unavailable
    import docx
    docx_file = tmp_path / "fallback.docx"
    d = docx.Document()
    d.add_paragraph("Fallback content")
    d.save(str(docx_file))
    panel.load(str(docx_file))
    monkeypatch.setattr(dp_mod, "is_qlmanage_available", lambda: False)
    panel.toggle_quicklook_preview(True)
    assert panel.content_stack.currentWidget() is panel.browser
    assert not panel.quicklook_btn.isChecked()
    assert not panel.error_banner.isHidden()
    panel.cleanup()


