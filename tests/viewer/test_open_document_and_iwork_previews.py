"""Styled .odt and .odp files, and the previews stored in Apple iWork files."""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QImage

from atbcmder.ui.universal_viewer import iwork_quicklook, odf_render
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
from atbcmder.ui.universal_viewer.iwork_quicklook import cleanup_temp_dir, extract_iwork_preview
from atbcmder.ui.universal_viewer.odf_render import render_text_document
from atbcmder.ui.universal_viewer.odf_styles import OdfError, background, pixels, text_color
from atbcmder.ui.universal_viewer.odp_slides import render_slides
from atbcmder.ui.universal_viewer.office_odf import parse_ods_workbook
from tests.viewer._odf_files import SLIDES_BODY, TEXT_BODY, write_odf


def _picture(kind: str = "PNG") -> bytes:
    image = QImage(40, 30, QImage.Format.Format_RGB32)
    image.fill(0x3377AA)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, kind)
    return bytes(data.data())


def test_text_document_keeps_its_structure(tmp_path: Path) -> None:
    pages, words = render_text_document(write_odf(tmp_path / "a.odt", TEXT_BODY, dot=_picture()))
    assert len(pages) == 2 and words > 15
    first, second = pages
    assert first.startswith('<h1 style="color:rgb(') and ';font-weight:bold">Yearly Report</h1>' in first
    assert '<p style="text-align:center">' in first
    assert "font-weight:bold;color:rgb(255,0,0)" in first and "Ada &lt;b&gt;" in first
    assert "font-style:italic;text-decoration:underline" in first
    assert 'vertical-align:super">2</span>&nbsp;&nbsp;&nbsp;end<br/>next<sup>[1]</sup>' in first
    assert "<ol><li>First<ul><li>Inner</li></ul></li><li>Second</li></ol>" in first
    assert '<th>City</th><th colspan="2">Sales</th>' in first
    assert '<td bgcolor="#46ffff00">Oslo</td><td>7</td><td>7</td>' in first
    assert 'href="https://example.com/?a=1&amp;b=2"' in first and "javascript" not in first
    assert "Chapter two" in second and second.count("<img ") == 1 and "data:image/png;base64," in second
    assert "A foot note." in second


def test_damaged_and_hostile_documents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "empty.odt"
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("mimetype", "x")
    with pytest.raises(OdfError):
        render_text_document(str(empty))
    nested = "<text:list><text:list-item>" * 300 + "<text:p>deep</text:p>" + "</text:list-item></text:list>" * 300
    render_text_document(write_odf(tmp_path / "deep.odt", nested))
    monkeypatch.setattr(odf_render, "MAX_IMAGE_BYTES", 10)
    pages, _ = render_text_document(write_odf(tmp_path / "big.odt", TEXT_BODY, dot=_picture()))
    assert "<img" not in "".join(pages)
    wide = '<table:table><table:table-row table:number-rows-repeated="9999999"><table:table-cell table:number-columns-repeated="9999999"><text:p>x</text:p></table:table-cell></table:table-row></table:table>'
    pages, _ = render_text_document(write_odf(tmp_path / "wide.odt", wide))
    assert pages[0].count("<th") <= 100 * 100


def test_colours_suit_both_themes() -> None:
    assert text_color("#000000") == text_color("#808080") == text_color("nonsense") == ""
    assert text_color("#ff0000") == "rgb(255,0,0)"
    assert text_color("#000080") not in ("", "rgb(0,0,128)")  # too dark for a dark page
    assert background("#" + "f" * 6) == "" and background("#00ff00") == "rgba(0,255,0,70)"
    assert round(pixels("2.54cm")) == 96 and pixels("50%") == pixels(None) == 0


def test_slides_follow_the_layout(tmp_path: Path) -> None:
    first, second = render_slides(write_odf(tmp_path / "a.odp", SLIDES_BODY, kind="presentation"))
    assert first.title == "Plans & Goals" and first.notes == "Say hello."
    body = first.body
    assert body.index("Left") < body.index("Right column") < body.index("Box below")
    assert body.count("<td") == 2 and "<ol><li>" in body and "Page footer" not in body
    assert second.title == "Only a name" and second.body == ""


def test_document_panel_reads_odt_without_the_system_converter(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(DocumentPanel, "_load_legacy_doc", lambda *_: pytest.fail("not needed"))
    panel = DocumentPanel()
    qtbot.addWidget(panel)
    path = write_odf(tmp_path / "a.odt", TEXT_BODY, dot=_picture())
    for use_worker in (False, True):
        panel.load(path, async_load=use_worker)
        qtbot.waitUntil(lambda: not panel.is_loading, timeout=5000)
        text = panel.browser.toPlainText()
        assert "Yearly Report" in text and "Inner" in text and "Chapter two" in text
        assert panel._total_pages == 2
    panel.cleanup()


def test_ods_rows_in_groups_are_shown(tmp_path: Path) -> None:
    def row(text: str) -> str:
        return f"<table:table-row><table:table-cell><text:p>{text}</text:p></table:table-cell></table:table-row>"

    path = write_odf(tmp_path / "a.ods", (
        f'<table:table table:name="T"><table:table-header-rows>{row("head")}</table:table-header-rows>'
        f"<table:table-row-group>{row('one')}<table:table-row-group>{row('two')}</table:table-row-group></table:table-row-group>"
        f"{row('three')}</table:table>"), kind="spreadsheet")
    assert [cells for cells in parse_ods_workbook(path)[0].rows] == [["head"], ["one"], ["two"], ["three"]]


@pytest.mark.parametrize(("names", "expected"), [
    (["preview.jpg", "preview-web.jpg", "preview-micro.jpg"], "preview.jpg"),
    (["preview-web.jpg", "preview-micro.jpg"], "preview-web.jpg"),
    (["preview.jpg", "QuickLook/Preview.pdf"], "QuickLook/Preview.pdf"),
    (["Index/Document.iwa"], None),
])
def test_iwork_previews_at_the_top_of_the_archive(tmp_path: Path, names: list[str], expected: str | None) -> None:
    path = tmp_path / "book.numbers"
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, _picture("JPG"))
    result = extract_iwork_preview(str(path))
    assert (result.source_entry if result else None) == expected
    if result:
        assert Path(result.preview_path).read_bytes() == _picture("JPG")
        cleanup_temp_dir(result.temp_dir)


def test_iwork_archive_bombs_are_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "bomb.pages"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("preview.jpg", b"\0" * 5_000_000)
    assert extract_iwork_preview(str(path)) is None
    monkeypatch.setattr(iwork_quicklook, "MAX_IWORK_PREVIEW_BYTES", 10)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("preview.jpg", _picture("JPG"))
    assert extract_iwork_preview(str(path)) is None


def test_iwork_package_folder_with_preview_at_the_top(tmp_path: Path) -> None:
    package = tmp_path / "talk.key"
    package.mkdir()
    (package / "preview.jpg").write_bytes(_picture("JPG"))
    result = extract_iwork_preview(str(package))
    assert result is not None and result.kind == "image"
    cleanup_temp_dir(result.temp_dir)
    (package / "preview.jpg").unlink()
    (tmp_path / "secret.jpg").write_bytes(b"x")
    (package / "preview.jpg").symlink_to(tmp_path / "secret.jpg")
    assert extract_iwork_preview(str(package)) is None
