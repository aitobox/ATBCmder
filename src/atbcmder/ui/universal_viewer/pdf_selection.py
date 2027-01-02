"""Text selection in PDF documents: across pages, from anywhere on a page, and single words. Widget-free.

``QPdfDocument.getSelection`` only works if both points are on a letter. People also start in the
margin or end below the last line, so points are first moved to the nearest gap between letters.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtPdf import QPdfDocument, QPdfSelection

#: A selection over more pages is cut off.
MAX_SELECTED_PAGES = 200
_KEPT_PAGES = 8
#: How much more a line counts that is further up or down than one that is further left or right.
_LINE_WEIGHT = 8.0


@dataclass
class TextSelection:
    """Selected text, and where it is on each page in PDF units."""

    text: str = ""
    bounds: dict[int, list[QRectF]] = field(default_factory=dict)


@dataclass
class _PageText:
    text: str
    letters: list[QRectF]
    #: Position in *text* of each of the letters, if that is known without asking.
    places: list[int] | None


def _rects(selection: QPdfSelection) -> list[QRectF]:
    # Polygons, or rectangles in some versions of PySide6.
    return [shape if isinstance(shape, QRectF) else shape.boundingRect() for shape in selection.bounds()]


def _in_word(char: str) -> bool:
    return char.isalnum() or char in "_'’-"


class PdfTextPicker:
    """Finds text by position. :meth:`clear` must be called when the document is loaded anew."""

    def __init__(self, doc: QPdfDocument) -> None:
        self._doc = doc
        self._pages: OrderedDict[int, _PageText] = OrderedDict()

    def clear(self) -> None:
        self._pages.clear()

    def _page(self, page: int) -> _PageText:
        known = self._pages.get(page)
        if known is None:
            everything = self._doc.getAllText(page)
            text, letters = everything.text(), _rects(everything)
            places = [index for index, char in enumerate(text) if not char.isspace()]
            known = self._pages[page] = _PageText(text, letters, places if len(places) == len(letters) else None)
            while len(self._pages) > _KEPT_PAGES:
                self._pages.popitem(last=False)
        self._pages.move_to_end(page)
        return known

    def _nearest(self, page: int, point: QPointF) -> tuple[int, QRectF] | None:
        """Index in the text and position of the letter nearest to *point*."""
        known, x, y = self._page(page), point.x(), point.y()
        if not known.letters:
            return None

        def distance(number: int) -> float:
            rect = known.letters[number]
            across = max(rect.left() - x, 0.0, x - rect.right())
            return across + _LINE_WEIGHT * max(rect.top() - y, 0.0, y - rect.bottom())

        number = min(range(len(known.letters)), key=distance)
        rect = known.letters[number]
        if known.places is not None:
            return known.places[number], rect
        if number == 0:
            return len(known.text) - len(known.text.lstrip()), rect
        probe = self._doc.getSelection(page, known.letters[0].center(), rect.center())
        return (probe.endIndex(), rect) if probe.isValid() else None

    def _gap(self, page: int, point: QPointF) -> int:
        """Index of the gap between letters that is nearest to *point*."""
        found = self._nearest(page, point)
        if found is None:
            return 0
        index, rect = found
        return index + 1 if point.x() > rect.center().x() else index

    def between(self, start_page: int, start: QPointF, end_page: int, end: QPointF) -> TextSelection:
        """Text from one point to another, in either direction."""
        if end_page < start_page:
            start_page, start, end_page, end = end_page, end, start_page, start
        result, parts = TextSelection(), []
        last = min(end_page, start_page + MAX_SELECTED_PAGES - 1, self._doc.pageCount() - 1)
        for page in range(max(0, start_page), last + 1):
            first_gap = self._gap(page, start) if page == start_page else 0
            last_gap = self._gap(page, end) if page == end_page else len(self._page(page).text)
            self._add(result, parts, page, min(first_gap, last_gap), max(first_gap, last_gap))
        result.text = "\n".join(parts)
        return result

    def word_at(self, page: int, point: QPointF) -> TextSelection:
        """The word at *point*; empty if there is none."""
        found = self._nearest(page, point)
        text = self._page(page).text
        if found is None or not found[1].adjusted(-3, -3, 3, 3).contains(point) or not _in_word(text[found[0]]):
            return TextSelection()
        start = end = found[0]
        while start > 0 and _in_word(text[start - 1]):
            start -= 1
        while end < len(text) and _in_word(text[end]):
            end += 1
        result, parts = TextSelection(), []
        self._add(result, parts, page, start, end)
        result.text = "".join(parts)
        return result

    def _add(self, result: TextSelection, parts: list[str], page: int, start: int, end: int) -> None:
        if end <= start:
            return
        selection = self._doc.getSelectionAtIndex(page, start, end - start)
        if selection.isValid() and selection.text():
            parts.append(selection.text())
            result.bounds[page] = _joined(_rects(selection))


def _joined(letters: list[QRectF]) -> list[QRectF]:
    """One rectangle for each run of letters on a line, so that the mark has no gaps."""
    lines: list[QRectF] = []
    for rect in letters:
        line = lines[-1] if lines else None
        if line is not None and min(line.bottom(), rect.bottom()) - max(line.top(), rect.top()) > 0 and (
                -rect.height() < rect.left() - line.right() < 2 * max(rect.height(), line.height())):
            lines[-1] = line.united(rect)
        else:
            lines.append(QRectF(rect))
    return lines
