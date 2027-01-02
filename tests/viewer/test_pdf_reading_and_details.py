"""PDF: spreads from right to left, selection, search results, page layout, attachments and forms."""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMarginsF, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QHBoxLayout

pytest.importorskip("PySide6.QtPdf")
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView

from atbcmder.ui.universal_viewer import pdf_details, pdf_details_view
from atbcmder.ui.universal_viewer.pdf_layout import page_at, page_rect, rects_on_screen
from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel
from atbcmder.ui.universal_viewer.pdf_selection import PdfTextPicker

RIGHT, LEFT = QHBoxLayout.Direction.RightToLeft, QHBoxLayout.Direction.LeftToRight


def _write_pdf(path: Path, pages: int = 5) -> str:
    """Each page has six lines such as ``Page 2 line 3 well-known words``, 40 points apart."""
    writer = QPdfWriter(str(path))
    writer.setResolution(72)
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.A5), QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0)))
    painter = QPainter(writer)
    painter.setFont(QFont("Helvetica", 14))
    for page in range(1, pages + 1):
        if page > 1:
            writer.newPage()
        for line in range(1, 7):
            painter.drawText(QPointF(30, 40 * line), f"Page {page} line {line} well-known words")
    painter.end()
    return str(path)


@pytest.fixture
def panel(tmp_path: Path, qtbot) -> PdfPanel:
    result = PdfPanel()
    qtbot.addWidget(result)
    result.resize(700, 500)
    result.show()
    result.load(_write_pdf(tmp_path / "book.pdf"))
    yield result
    result.cleanup()


@pytest.fixture
def document(tmp_path: Path, qapp) -> QPdfDocument:
    result = QPdfDocument()
    result.load(_write_pdf(tmp_path / "text.pdf", 3))
    return result


# -- spreads ---------------------------------------------------------------

def test_cover_stands_on_the_side_it_has_in_the_book(panel: PdfPanel) -> None:
    def sides() -> tuple[object, int]:
        return panel.views_layout.direction(), panel.nav.currentPage()

    panel.toggle_page_mode_btn.click()
    panel.toggle_dual_btn.click()
    assert sides() == (LEFT, 0)  # pages 1 and 2
    panel.toggle_cover_offset_btn.click()
    assert sides() == (RIGHT, 0) and panel.view_right.isHidden()  # page 1 alone, on the right
    panel._nav_next()
    assert sides() == (LEFT, 1)  # pages 2 and 3
    panel.toggle_rtl_btn.click()
    assert sides() == (RIGHT, 1)
    panel._nav_prev()
    assert sides() == (LEFT, 0)
    panel.toggle_dual_btn.click()
    assert sides() == (LEFT, 0) and panel.toggle_rtl_btn.isHidden()


def test_arrow_keys_follow_the_reading_direction(panel: PdfPanel, qtbot) -> None:
    panel.toggle_page_mode_btn.click()
    panel.toggle_dual_btn.click()
    panel.set_right_to_left(True)
    qtbot.keyClick(panel.view, Qt.Key.Key_Left)
    assert panel.nav.currentPage() == 2
    qtbot.keyClick(panel.view, Qt.Key.Key_Right)
    assert panel.nav.currentPage() == 0


def test_reading_direction_is_remembered(panel: PdfPanel, qtbot) -> None:
    path = panel.filepath
    panel.toggle_dual_btn.click()
    panel.set_right_to_left(True)
    panel.cleanup()
    other = PdfPanel()
    qtbot.addWidget(other)
    other.load(path)
    assert other.reads_right_to_left and other.views_layout.direction() == RIGHT
    other.cleanup()


# -- layout and selection --------------------------------------------------

@pytest.mark.parametrize("mode", [
    QPdfView.ZoomMode.Custom, QPdfView.ZoomMode.FitToWidth, QPdfView.ZoomMode.FitInView])
def test_points_and_rectangles_agree_with_what_is_painted(panel: PdfPanel, qtbot, mode: QPdfView.ZoomMode) -> None:
    view = panel.view
    view.setZoomMode(mode)
    view.setZoomFactor(1.3)
    view.verticalScrollBar().setValue(10)
    letter = panel.doc.getSelectionAtIndex(0, 0, 1).boundingRectangle()
    spot = rects_on_screen(view, panel.doc, 0, [letter])[0]
    page, point = page_at(view, panel.doc, spot.center())
    assert page == 0 and (point - letter.center()).manhattanLength() < 0.5
    # The letter must be painted there, and nothing just left of it.
    qtbot.waitUntil(lambda: _darkest(view, spot.center().toPoint(), spot.size().toSize()) < 120, timeout=5000)
    beside = (spot.center() - QPointF(spot.width() * 2, 0)).toPoint()
    assert _darkest(view, beside, spot.size().toSize()) > 200


def _darkest(view: QPdfView, center: QPoint, size: QSize) -> int:
    image = view.viewport().grab().toImage()
    ratio = image.devicePixelRatio()
    return min(
        image.pixelColor(int(x * ratio), int(y * ratio)).lightness()
        for x in range(center.x() - size.width() // 2, center.x() + size.width() // 2 + 1)
        for y in range(center.y() - size.height() // 2, center.y() + size.height() // 2 + 1))


def test_layout_of_long_documents_is_calculated_once(tmp_path: Path, panel: PdfPanel, qtbot) -> None:
    panel.load(_write_pdf(tmp_path / "long.pdf", 800))
    qtbot.waitUntil(lambda: panel.doc.pageCount() == 800, timeout=5000)
    page_rect(panel.view, panel.doc, 0)
    start = time.perf_counter()
    for _ in range(200):
        page_at(panel.view, panel.doc, QPointF(100, 100))
    assert time.perf_counter() - start < 0.1


def test_selection_may_start_and_end_outside_of_the_text(document: QPdfDocument) -> None:
    picker = PdfTextPicker(document)
    lines = document.getAllText(0).text().split()
    assert picker.between(0, QPointF(0, 0), 0, QPointF(419, 594)).text.split() == lines
    assert picker.between(0, QPointF(419, 594), 0, QPointF(0, 0)).text.split() == lines
    second = picker.between(0, QPointF(0, 77), 0, QPointF(400, 77))
    assert second.text == "Page 1 line 2 well-known words" and len(second.bounds[0]) == 1
    assert picker.between(0, QPointF(0, 77), 0, QPointF(0, 77)).text == ""


def test_selection_across_pages(document: QPdfDocument) -> None:
    picker = PdfTextPicker(document)
    forward = picker.between(0, QPointF(0, 238), 2, QPointF(400, 38))
    assert forward.text.split("\n")[0] == "Page 1 line 6 well-known words"
    assert forward.text.endswith("Page 3 line 1 well-known words") and "Page 2 line 3" in forward.text
    assert sorted(forward.bounds) == [0, 1, 2] and len(forward.bounds[1]) == 6
    assert picker.between(2, QPointF(400, 38), 0, QPointF(0, 238)) == forward


def test_double_click_selects_a_word(panel: PdfPanel, qtbot) -> None:
    start = panel.doc.getAllText(0).text().index("well-known")
    word = panel.doc.getSelectionAtIndex(0, start, 10).boundingRectangle()
    spot = rects_on_screen(panel.view, panel.doc, 0, [word])[0].center().toPoint()
    qtbot.mouseDClick(panel.view.viewport(), Qt.MouseButton.LeftButton, pos=spot)
    assert panel.copy_selection() and QApplication.clipboard().text() == "well-known"
    picker = PdfTextPicker(panel.doc)
    assert picker.word_at(0, QPointF(200, 500)).text == ""


def test_dragging_over_a_page_break_selects_on_both_pages(panel: PdfPanel, qtbot) -> None:
    viewport = panel.view.viewport()
    panel.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
    page_height = page_rect(panel.view, panel.doc, 0).height()
    panel.view.verticalScrollBar().setValue(page_height - 300)
    first = QPoint(5, int(page_rect(panel.view, panel.doc, 0).bottom() - page_height * 0.62))
    first.setY(max(5, first.y()))
    second = QPoint(600, page_rect(panel.view, panel.doc, 1).top() + 90)
    qtbot.mousePress(viewport, Qt.MouseButton.LeftButton, pos=first)
    qtbot.mouseMove(viewport, second)
    qtbot.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=second)
    assert "Page 2 line 1" in panel._selected_text
    assert 1 in panel._selected_bounds


# -- search results --------------------------------------------------------

def test_results_show_the_text_around_each_match(panel: PdfPanel, qtbot) -> None:
    panel.search_input.setText("line 3")
    qtbot.waitUntil(lambda: panel.search_results_list.count() == 5, timeout=5000)
    first = panel.search_results_list.item(0)
    assert first.text().startswith("p.1: …") and "[line 3] well-known" in first.text()
    panel.search_results_list.itemClicked.emit(panel.search_results_list.item(3))
    assert panel.nav.currentPage() == 3
    panel.search_input.setText("nothing like this")
    qtbot.wait(200)
    assert panel.search_results_list.count() == 0


# -- attachments, annotations, form fields ----------------------------------

def _write_details(path: Path, source: str, password: str = "") -> str:
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

    writer = pypdf.PdfWriter(clone_from=source)
    writer.add_attachment("../notes.txt", b"hello")
    writer.add_attachment("data.bin", bytes(range(256)))

    def note(**entries: object) -> DictionaryObject:
        rect = ArrayObject([NumberObject(number) for number in (10, 10, 60, 30)])
        return DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Rect"): rect, **{
            NameObject("/" + key): value for key, value in entries.items()}})

    name, text = NameObject, TextStringObject
    page = writer.pages[1]
    fields = [writer._add_object(note(Subtype=name("/Widget"), FT=name("/Tx"), T=text("city"), V=text("Oslo"))),
              writer._add_object(note(Subtype=name("/Widget"), FT=name("/Btn"), T=text("agree"), V=name("/Yes")))]
    others = [writer._add_object(note(Subtype=name("/Highlight"), T=text("Ada"), Contents=text("Check this"))),
              writer._add_object(note(Subtype=name("/Link")))]
    page[name("/Annots")] = ArrayObject(fields + others)
    writer._root_object[name("/AcroForm")] = DictionaryObject({name("/Fields"): ArrayObject(fields)})
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    writer.write(str(path))
    return str(path)


@pytest.mark.parametrize("password", ["", "secret"])
def test_details_are_read(tmp_path: Path, qapp, password: str) -> None:
    path = _write_details(tmp_path / "form.pdf", _write_pdf(tmp_path / "plain.pdf", 2), password)
    details = pdf_details.read_details(path, password)
    names = [item.name for item in details.attachments]
    assert sorted(names) == ["../notes.txt", "data.bin"]
    assert pdf_details.read_attachment(path, names.index("data.bin"), password) == bytes(range(256))
    assert details.annotations == [pdf_details.Annotation(1, "Highlight", "Ada", "Check this")]
    assert details.fields == [pdf_details.FormField("city", "Oslo"), pdf_details.FormField("agree", "Yes")]
    with pytest.raises(LookupError):
        pdf_details.read_attachment(path, 9, password)


@pytest.mark.parametrize(("name", "safe"), [
    ("../../etc/passwd", "passwd"), ("C:\\temp\\a.txt", "a.txt"), ("..", "attachment"), ("a\0b:c", "abc"), ("", "attachment")])
def test_names_of_attachments_are_harmless(name: str, safe: str) -> None:
    assert pdf_details.safe_name(name) == safe


def test_details_page_loads_when_shown(tmp_path: Path, panel: PdfPanel, qtbot, monkeypatch) -> None:
    panel.load(_write_details(tmp_path / "form.pdf", _write_pdf(tmp_path / "plain.pdf", 3)))
    view = panel.details_view
    qtbot.waitUntil(lambda: bool(view._filepath), timeout=5000)
    assert view.details is None and not view.is_running
    panel.toggle_bookmarks_btn.click()
    panel.btn_tab_details.click()
    qtbot.waitUntil(lambda: view.details is not None, timeout=5000)
    groups = [view.tree.topLevelItem(row) for row in range(view.tree.topLevelItemCount())]
    assert [group.childCount() for group in groups] == [2, 1, 2]
    view.tree.itemClicked.emit(groups[1].child(0), 0)
    assert panel.nav.currentPage() == 1

    row = next(row for row in range(2) if "notes" in groups[0].child(row).text(0))
    groups[0].child(row).setSelected(True)
    asked: list[str] = []
    monkeypatch.setattr(pdf_details_view.QFileDialog, "getSaveFileName", lambda _p, _t, name: (
        asked.append(name) or str(tmp_path / "saved.txt"), ""))
    view.save_btn.click()
    qtbot.waitUntil(lambda: (tmp_path / "saved.txt").exists() and not view.is_running, timeout=5000)
    assert asked == ["notes.txt"] and (tmp_path / "saved.txt").read_bytes() == b"hello"


def test_details_page_without_the_optional_package(panel: PdfPanel, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_details_view, "is_available", lambda: False)
    panel.toggle_bookmarks_btn.click()
    panel.btn_tab_details.click()
    assert "pypdf" in panel.details_view.message.text() and not panel.details_view.is_running


def test_damaged_file_in_details_page(tmp_path: Path, panel: PdfPanel, qtbot) -> None:
    pytest.importorskip("pypdf")
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 nothing")
    view = panel.details_view
    panel.toggle_bookmarks_btn.click()
    panel.btn_tab_details.click()
    view.set_document(str(tmp_path / "broken.pdf"))
    qtbot.waitUntil(lambda: not view.is_running and bool(view.message.text()), timeout=5000)
    assert not view.details and not view.message.isHidden()
