"""Where a ``QPdfView`` paints its pages. Qt keeps this to itself, so it is calculated the same way."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import Any, Optional
from weakref import WeakKeyDictionary

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView


@dataclass(frozen=True)
class _Layout:
    """Pages in the coordinates of the whole document, before scrolling."""

    first: int
    rects: list[QRect]
    tops: list[int]


_layouts: WeakKeyDictionary[QPdfView, tuple[tuple[Any, ...], _Layout]] = WeakKeyDictionary()


def forget_layout(view: QPdfView) -> None:
    """To be called when the document of *view* was loaded anew."""
    _layouts.pop(view, None)


def _build(view: QPdfView, doc: QPdfDocument, pages: range) -> _Layout:
    margins, viewport, spacing = view.documentMargins(), view.viewport().size(), view.pageSpacing()
    screen = QGuiApplication.primaryScreen()
    resolution = screen.logicalDotsPerInch() / 72.0 if screen is not None else 1.0
    mode, factor = view.zoomMode(), view.zoomFactor()
    bounds = QSize(viewport.width() - margins.left() - margins.right(), viewport.height() - spacing)

    def size_of(index: int) -> QSize:
        points = doc.pagePointSize(index)
        if mode == QPdfView.ZoomMode.Custom:
            return (points * resolution * factor).toSize()
        size = (points * resolution).toSize()
        if size.isEmpty():
            return size
        if mode == QPdfView.ZoomMode.FitToWidth:
            return size * (bounds.width() / size.width())
        return size.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio)

    sizes = [size_of(index) for index in pages]
    width = max(max(size.width() for size in sizes) + margins.left() + margins.right(), viewport.width())
    rects, top = [], margins.top()
    for size in sizes:
        rects.append(QRect((width - size.width()) // 2, top, size.width(), size.height()))
        top += size.height() + spacing
    return _Layout(pages.start, rects, [rect.top() for rect in rects])


def _layout(view: QPdfView, doc: Optional[QPdfDocument]) -> Optional[_Layout]:
    count = doc.pageCount() if doc is not None else 0
    if doc is None or count <= 0:
        return None
    pages = range(count)
    if view.pageMode() == QPdfView.PageMode.SinglePage:
        page = max(0, min(view.pageNavigator().currentPage(), count - 1))
        pages = range(page, page + 1)
    size = view.viewport().size()
    key = (id(doc), pages, size.width(), size.height(), view.zoomMode(), view.zoomFactor())
    known = _layouts.get(view)
    if known is None or known[0] != key:
        known = _layouts[view] = key, _build(view, doc, pages)
    return known[1]


def page_rect(view: QPdfView, doc: QPdfDocument, page: int) -> QRect:
    """Where *view* paints *page*, in viewport pixels."""
    if not 0 <= page < doc.pageCount():
        return QRect()
    layout = _layout(view, doc)
    if layout is None:
        return QRect()
    if 0 <= page - layout.first < len(layout.rects):
        rect = layout.rects[page - layout.first]
    else:  # not on show in single page mode: where it will be
        rect = _build(view, doc, range(page, page + 1)).rects[0]
    return rect.translated(-view.horizontalScrollBar().value(), -view.verticalScrollBar().value())


def page_at(view: QPdfView, doc: Optional[QPdfDocument], position: QPointF) -> tuple[int, QPointF]:
    """The page at or nearest to *position*, and the point on it in PDF units; page -1 without a document."""
    layout = _layout(view, doc)
    if layout is None or doc is None:
        return -1, QPointF()
    x = position.x() + view.horizontalScrollBar().value()
    y = position.y() + view.verticalScrollBar().value()
    index = max(0, bisect_right(layout.tops, y) - 1)
    rect = layout.rects[index]
    page = layout.first + index
    points = doc.pagePointSize(page)
    if rect.isEmpty() or points.isEmpty():
        return page, QPointF()
    return page, QPointF(
        max(0.0, min(1.0, (x - rect.x()) / rect.width())) * points.width(),
        max(0.0, min(1.0, (y - rect.y()) / rect.height())) * points.height())


def rects_on_screen(view: QPdfView, doc: Optional[QPdfDocument], page: int, rects: list[QRectF]) -> list[QRectF]:
    """Rectangles on *page* in PDF units as viewport pixels; none if the page is not on show."""
    layout = _layout(view, doc)
    if layout is None or doc is None or not 0 <= page - layout.first < len(layout.rects):
        return []
    shown, points = QRectF(page_rect(view, doc, page)), doc.pagePointSize(page)
    if points.isEmpty():
        return []
    across, down = shown.width() / points.width(), shown.height() / points.height()
    return [QRectF(shown.x() + rect.x() * across, shown.y() + rect.y() * down,
                   rect.width() * across, rect.height() * down) for rect in rects]
