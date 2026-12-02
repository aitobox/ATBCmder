"""Rendering fidelity for EPUB, DOCX, XLS/XLSX/CSV and PPT/PPTX previews."""
from __future__ import annotations

import csv
import datetime
import struct
from types import SimpleNamespace

import pytest

from atbcmder.ui.universal_viewer.epub_scheme import resolve_epub_href

def _png_bytes() -> bytes:
    """A valid 2x2 PNG (needs a QApplication; tests use the qtbot fixture)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage
    img = QImage(2, 2, QImage.Format.Format_RGB32)
    img.fill(0x3366CC)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data.data())


# ---------------------------------------------------------------------------
# EPUB
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("href, base, expected", [
    ("../images/a.png", "OEBPS/text/ch1.xhtml", ("OEBPS/images/a.png", "")),
    ("./ch2.xhtml#sec", "OEBPS/ch1.xhtml", ("OEBPS/ch2.xhtml", "sec")),
    ("%E7%AC%AC%E4%B8%80%E7%AB%A0.xhtml", "OEBPS/nav.xhtml", ("OEBPS/第一章.xhtml", "")),
    ("#top", "OEBPS/ch1.xhtml", ("OEBPS/ch1.xhtml", "top")),
    ("/OEBPS/x.css", "anything/y.xhtml", ("OEBPS/x.css", "")),
    ("My%20Chapter.xhtml", "", ("My Chapter.xhtml", "")),
])
def test_resolve_epub_href(href, base, expected):
    assert resolve_epub_href(href, base) == expected


@pytest.fixture
def real_ebooklib(monkeypatch):
    """The real ebooklib, even if another test module left a MagicMock in sys.modules."""
    import importlib
    import sys
    from unittest.mock import MagicMock
    from atbcmder.ui.universal_viewer import epub_panel
    for name in ("ebooklib", "ebooklib.epub"):
        if isinstance(sys.modules.get(name), MagicMock):
            monkeypatch.delitem(sys.modules, name)
    real = importlib.import_module("ebooklib.epub")
    monkeypatch.setattr(epub_panel, "epub", real, raising=False)
    monkeypatch.setattr(epub_panel, "EBOOK_AVAILABLE", True)
    return real


def _make_epub(path) -> None:
    import importlib
    epub = importlib.import_module("ebooklib.epub")
    book = epub.EpubBook()
    book.set_identifier("id1")
    book.set_title("测试书")
    book.set_language("zh")
    img = epub.EpubItem(uid="img", file_name="images/封面.png", media_type="image/png", content=_png_bytes())
    ch1 = epub.EpubHtml(title="第一章", file_name="text/第一章.xhtml", lang="zh")
    ch1.content = '<html><body><h1>第一章</h1><img src="../images/%E5%B0%81%E9%9D%A2.png"/></body></html>'
    ch2 = epub.EpubHtml(title="Two", file_name="text/two.xhtml")
    ch2.content = '<html><body><h1 id="x">Two</h1></body></html>'
    for item in (img, ch1, ch2):
        book.add_item(item)
    book.toc = (epub.Link("text/%E7%AC%AC%E4%B8%80%E7%AB%A0.xhtml", "第一章", "c1"),
                epub.Link("text/two.xhtml#x", "Two", "c2"))
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", ch1, ch2]
    epub.write_epub(str(path), book)


def test_simple_epub_resolves_cjk_toc_and_relative_images(tmp_path, qtbot, real_ebooklib):
    from atbcmder.ui.universal_viewer.epub_panel import SimpleEpubPanel
    path = tmp_path / "book.epub"
    _make_epub(path)
    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    assert panel.error_banner.isHidden(), panel.error_label.text()

    entries = panel.model.toc
    assert entries[0].chapter_index >= 0  # percent-encoded CJK href resolves
    assert entries[1].chapter_index >= 0

    panel._load_chapter(entries[0].chapter_index)
    assert panel.text_browser.base_href.endswith("第一章.xhtml")
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QImage, QTextDocument
    img = panel.text_browser.loadResource(QTextDocument.ResourceType.ImageResource,
                                          QUrl("../images/%E5%B0%81%E9%9D%A2.png"))
    assert isinstance(img, QImage) and not img.isNull()
    panel.cleanup()


def test_epub_load_error_is_inline_not_modal(tmp_path, qtbot, monkeypatch, real_ebooklib):
    from PySide6.QtWidgets import QMessageBox
    from atbcmder.ui.universal_viewer.epub_panel import SimpleEpubPanel
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail("modal dialog shown"))
    bad = tmp_path / "bad.epub"
    bad.write_bytes(b"not a zip")
    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    panel.load(str(bad))
    assert not panel.error_banner.isHidden()
    assert panel.error_label.text()
    panel.cleanup()


def test_epub_night_mode_follows_app_theme(qtbot):
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.universal_viewer.epub_panel import SimpleEpubPanel
    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    tm = ThemeManager.instance()
    monkey_dark = {"value": True}
    original = tm.is_dark
    tm.is_dark = lambda: monkey_dark["value"]  # type: ignore[method-assign]
    try:
        tm.theme_changed.emit("dark")
        assert panel._dark_mode and panel.theme_btn.isChecked()
        monkey_dark["value"] = False
        tm.theme_changed.emit("light")
        assert not panel._dark_mode
    finally:
        tm.is_dark = original  # type: ignore[method-assign]
        panel.cleanup()


def test_epub_scheme_registration_is_idempotent_and_safe():
    from atbcmder.ui.universal_viewer import epub_scheme
    # WebEngine is opt-in; without it registration is a harmless no-op.
    result = epub_scheme.register_epub_url_scheme()
    assert result in (True, False)


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------

def _make_docx(path) -> None:
    import docx
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    doc = docx.Document()
    doc.add_paragraph("Intro paragraph")
    doc.add_paragraph("First bullet", style="List Bullet")
    doc.add_paragraph("Nested bullet", style="List Bullet 2")
    doc.add_paragraph("Step one", style="List Number")
    doc.add_paragraph("Step two", style="List Number")

    para = doc.add_paragraph("Visit ")
    r_id = para.part.relate_to("https://example.com/docs", RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "the docs"
    run.append(text)
    link.append(run)
    para._p.append(link)

    img_path = path.parent / "pixel.png"
    img_path.write_bytes(_png_bytes())
    p_img = doc.add_paragraph("Logo: ")
    p_img.add_run().add_picture(str(img_path))
    p_img.add_run(" and again ")
    p_img.add_run().add_picture(str(img_path))
    doc.save(str(path))


def test_docx_keeps_lists_links_and_inline_images(tmp_path, qtbot):
    import docx
    from atbcmder.ui.universal_viewer.docx_render import DocxRenderer
    path = tmp_path / "rich.docx"
    _make_docx(path)
    pages, words = DocxRenderer(docx.Document(str(path)), max_image_width=300).render()
    body = "".join(pages)

    assert "<ul>" in body and body.count("<li>") >= 4
    assert "<ol" in body
    assert "Nested bullet" in body
    assert '<a href="https://example.com/docs">the docs</a>' in body
    # The same image twice, inline with its paragraph's text, on one page.
    assert body.count("<img ") == 2
    assert len(pages) == 1
    assert "Logo: <img" in body
    assert 'width="' in body
    assert words > 5


def test_docx_image_width_is_capped(tmp_path, qtbot):
    import docx
    from docx.shared import Inches
    from atbcmder.ui.universal_viewer.docx_render import DocxRenderer
    img_path = tmp_path / "pixel.png"
    img_path.write_bytes(_png_bytes())
    doc = docx.Document()
    doc.add_paragraph().add_run().add_picture(str(img_path), width=Inches(20))
    path = tmp_path / "wide.docx"
    doc.save(str(path))
    pages, _ = DocxRenderer(docx.Document(str(path)), max_image_width=400).render()
    assert 'width="400"' in "".join(pages)


def test_textutil_html_keeps_head_styles_and_headings(qtbot):
    from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
    panel = DocumentPanel()
    qtbot.addWidget(panel)
    panel._render_textutil_html(
        "<html><head><style>p.p1 {font: 12pt Helvetica}</style></head><body>"
        "<h1>Heading</h1><p class='p1'>Body</p><ul><li>item</li></ul></body></html>"
    )
    joined = "".join(panel._last_pages)
    assert "<style>" in joined and "<h1>Heading</h1>" in joined and "<ul>" in joined
    panel.cleanup()


# ---------------------------------------------------------------------------
# Spreadsheets
# ---------------------------------------------------------------------------

def test_xls_cells_decode_dates_numbers_booleans_and_errors():
    import xlrd
    from atbcmder.ui.universal_viewer.spreadsheet_panel import xls_cell_text
    book = SimpleNamespace(datemode=0)

    def cell(ctype, value):
        return SimpleNamespace(ctype=ctype, value=value)

    assert xls_cell_text(book, cell(xlrd.XL_CELL_DATE, 45292.0)) == "2024-01-01"
    assert xls_cell_text(book, cell(xlrd.XL_CELL_DATE, 45292.5)) == "2024-01-01 12:00:00"
    assert xls_cell_text(book, cell(xlrd.XL_CELL_NUMBER, 42.0)) == "42"
    assert xls_cell_text(book, cell(xlrd.XL_CELL_NUMBER, 3.25)) == "3.25"
    assert xls_cell_text(book, cell(xlrd.XL_CELL_BOOLEAN, 1)) == "TRUE"
    assert xls_cell_text(book, cell(xlrd.XL_CELL_ERROR, 0x07)) == "#DIV/0!"
    assert xls_cell_text(book, cell(xlrd.XL_CELL_EMPTY, "")) == ""


def test_xlsx_values_are_formatted(tmp_path, qtbot):
    import openpyxl
    from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
    path = tmp_path / "t.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["when", "count", "ok", "ratio"])
    ws.append([datetime.datetime(2024, 5, 6), 7, True, 0.5])
    wb.save(path)
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    model = panel.table_view.model()
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=3000)
    assert model._loaded_rows[1] == ["2024-05-06", "7", "TRUE", "0.5"]
    panel.cleanup()


def test_spreadsheet_search_honours_options(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
    path = tmp_path / "a.csv"
    path.write_text("name\nAlpha\nalpha\nalphabet\n")
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    panel._find_cell("alpha")
    assert panel.search_bar.match_label.text().endswith("/3")
    panel.search_bar.whole_word = True
    panel._find_cell("alpha")
    assert panel.search_bar.match_label.text().endswith("/2")
    panel.search_bar.case_sensitive = True
    panel._find_cell("alpha")
    assert panel.search_bar.match_label.text().endswith("/1")
    panel.search_bar.is_regex = True
    panel._find_cell("(")
    assert panel.search_bar.regex_error
    panel.cleanup()


def test_csv_long_fields_load(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel, raise_csv_field_limit
    assert raise_csv_field_limit() >= 64 * 1024 * 1024
    path = tmp_path / "long.csv"
    with open(path, "w", newline="") as fh:
        csv.writer(fh).writerows([["k", "v"], ["a", "x" * 300_000]])
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    model = panel.table_view.model()
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=3000)
    assert len(model._loaded_rows[1][1]) == 300_000
    panel.cleanup()


def test_oversized_workbook_is_refused_without_parsing(tmp_path, qtbot, monkeypatch):
    from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
    path = tmp_path / "big.xlsx"
    path.write_bytes(b"PK" + b"\0" * 2048)
    monkeypatch.setattr(SpreadsheetPanel, "MAX_WORKBOOK_SIZE", 1024)
    monkeypatch.setattr(SpreadsheetPanel, "_load_xlsx", lambda *a: pytest.fail("parsed"))
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    assert not panel.error_banner.isHidden()
    panel.cleanup()


# ---------------------------------------------------------------------------
# Presentations
# ---------------------------------------------------------------------------

def test_pptx_keeps_urls_and_short_english_lines(tmp_path, qtbot):
    from pptx import Presentation
    from pptx.util import Inches
    from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "Links"
    box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(2)).text_frame
    box.text = "See https://example.com/guide for details"
    box.add_paragraph().text = "Next Steps"
    path = tmp_path / "deck.pptx"
    prs.save(path)

    panel = PresentationPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    body = panel._last_body_html or ""
    assert "https://example.com/guide" in body
    assert "Next Steps" in body and "card-subheading" not in body
    assert panel._slide_start_blocks and len(panel._slide_start_blocks) == 1

    # Re-rendering for a theme switch keeps slide anchors indexed.
    panel._rendered_dark = None
    panel._apply_theme()
    assert len(panel._slide_start_blocks) == 1
    panel.cleanup()


def test_legacy_ppt_text_atoms_decode_utf16():
    from atbcmder.ui.universal_viewer.presentation_panel import extract_ppt_text_atoms
    chars = "季度总结 Q3".encode("utf-16-le")
    raw = (b"junk" + struct.pack("<HHI", 0, 0x0FA0, len(chars)) + chars
           + struct.pack("<HHI", 0, 0x0FA8, 5) + b"Hello")
    assert extract_ppt_text_atoms(raw) == ["季度总结 Q3", "Hello"]


def test_qlmanage_runnable_cleans_up_temp_dir_when_cancelled(tmp_path, monkeypatch):
    import threading
    from atbcmder.ui.universal_viewer import iwork_quicklook as iq

    created_dir = tmp_path / "ql_out"
    created_dir.mkdir()
    preview_file = created_dir / "preview.png"
    preview_file.write_bytes(b"\x89PNG\r\n\x1a\n")

    cancel = threading.Event()

    def _fake_run(filepath: str, *, size: int = 1600):
        # Simulate cancellation arriving while qlmanage is running.
        cancel.set()
        return str(preview_file), str(created_dir), None

    monkeypatch.setattr(iq, "run_qlmanage_preview", _fake_run)
    emitted: list[tuple] = []
    job = iq.QlmanageRunnable("sample.docx", 1, cancel=cancel)
    job.signals.finished.connect(lambda *args: emitted.append(args))
    job.run()

    assert not created_dir.exists()
    assert emitted == []


def test_workbook_load_runnable_closes_handles_when_cancelled(tmp_path, monkeypatch):
    import threading
    from atbcmder.ui.universal_viewer import spreadsheet_helpers as sh

    closed: list[str] = []

    class _FakeWb:
        def __init__(self, tag: str) -> None:
            self._tag = tag

        def close(self) -> None:
            closed.append(self._tag)

    cancel = threading.Event()
    calls = 0

    def _fake_load(_path: str, *, read_only: bool = True, data_only: bool = True):
        nonlocal calls
        calls += 1
        if calls == 2:
            cancel.set()
        return _FakeWb("values" if data_only else "formulas")

    import openpyxl
    monkeypatch.setattr(openpyxl, "load_workbook", _fake_load)

    emitted: list[tuple] = []
    job = sh.WorkbookLoadRunnable(str(tmp_path / "book.xlsx"), ".xlsx", 1, cancel=cancel)
    job.signals.finished.connect(lambda *args: emitted.append(args))
    job.run()

    assert set(closed) == {"values", "formulas"}
    assert emitted == []


def test_document_panel_reconnects_theme_after_cleanup_reload(tmp_path, qtbot):
    from docx import Document
    from atbcmder.ui.universal_viewer.document_panel import DocumentPanel

    path = tmp_path / "theme_reload.docx"
    doc = Document()
    doc.add_paragraph("Hello")
    doc.save(path)

    panel = DocumentPanel()
    qtbot.addWidget(panel)
    assert panel._theme_connected is True
    panel.cleanup()
    assert panel._theme_connected is False
    panel.load(str(path), async_load=False)
    assert panel._theme_connected is True
    panel.cleanup()
