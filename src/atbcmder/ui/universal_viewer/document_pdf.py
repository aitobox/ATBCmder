"""Writes rendered HTML slices to a PDF file a little at a time, so that the window stays usable.

``QTextDocument.print_`` lays out and paints the whole document in one go. It also takes the
pixel sizes of a style sheet for printer dots, which makes the text too small to read. Here
the text is laid out at 96 pixels to the inch, and the painter scales it to the printer.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Mapping, Optional, Sequence

from PySide6.QtCore import QMarginsF, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QFont,
    QFontMetricsF,
    QPageLayout,
    QPainter,
    QPalette,
    QPdfWriter,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
)

from .html_filler import HtmlFiller, Wrap
from .preview_images import ImageRef, decode_image

_log = logging.getLogger(__name__)

#: GUI-thread time spent per turn of the event loop.
_BUDGET_S = 0.01
_PIXELS_PER_INCH = 96
_PAGE_MARGIN_MM = 10.0
_TEXT_MARGIN_CM = 2.0
_PAGE_NUMBER_PIXELS = 11
#: A part starts on a new page if less than the rest of the page is left.
_FULL_PAGE = 0.8


class _PrintDocument(QTextDocument):
    """Loads the pictures that belong to the document, no wider than the page."""

    def __init__(self, parent: QObject, images: Mapping[str, ImageRef], image_width: int) -> None:
        super().__init__(parent)
        self._images = images
        self._image_width = image_width
        self.setUndoRedoEnabled(False)
        self.setUseDesignMetrics(True)

    def loadResource(self, type_: int, name: QUrl) -> Any:
        if type_ != QTextDocument.ResourceType.ImageResource:
            return None
        if name.scheme() == "data":
            return super().loadResource(type_, name)
        ref = self._images.get(name.toString())
        return decode_image(ref, min(ref.width, self._image_width)) if ref is not None else None


class PdfExport(QObject):
    """One export; the file appears under its name only once it is complete.

    Each part of a long document is laid out by itself, because the time Qt needs grows
    faster than the text. A part starts where the previous one ended on the page.
    """

    #: Percentage done.
    progressed = Signal(int)
    #: Whether the file was written.
    finished = Signal(bool)

    def __init__(
        self, parent: QObject, parts: Sequence[Sequence[str]], wrap: Wrap, path: str,
        images: Mapping[str, ImageRef], base_url: QUrl,
    ) -> None:
        super().__init__(parent)
        self._path = path
        self._partial = f"{path}.part"
        self._parts = parts
        self._wrap = wrap
        self._images = images
        self._base_url = base_url
        self._writer = QPdfWriter(self._partial)
        self._writer.setPageMargins(
            QMarginsF(_PAGE_MARGIN_MM, _PAGE_MARGIN_MM, _PAGE_MARGIN_MM, _PAGE_MARGIN_MM),
            QPageLayout.Unit.Millimeter)
        paper = self._writer.pageLayout().paintRectPixels(_PIXELS_PER_INCH)
        self._body = QRectF(0, 0, paper.width(), paper.height())
        self._margin = int(_TEXT_MARGIN_CM / 2.54 * _PIXELS_PER_INCH)
        self._painter: Optional[QPainter] = None
        self._document: Optional[_PrintDocument] = None
        self._filler: Optional[HtmlFiller] = None
        #: The part being written, its next page, and its number of pages.
        self._part = 0
        self._page = 0
        self._pages = 0
        #: Height on the first page that the previous part has used.
        self._used = 0.0
        self._number = 1
        self._slices_done = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._paint_some)

    def start(self) -> None:
        """Write the file a little at a time while the event loop runs."""
        painter = QPainter()
        if not painter.begin(self._writer):
            QTimer.singleShot(0, self, lambda: self._end(False))
            return
        self._painter = painter
        self._lay_out_part()

    def run(self) -> bool:
        """Write the file now; for callers that wait anyway."""
        outcome: list[bool] = []
        self.finished.connect(outcome.append)
        self.start()
        if self._painter is None:
            self._end(False)
        while not outcome:
            if self._filler is not None and self._filler.is_running:
                self._filler.complete_now()
            self._paint_some()
        return outcome[0]

    def cancel(self) -> None:
        """Stop and remove what has been written; :attr:`finished` is not emitted."""
        self._stop()
        self._remove_partial()

    # -- layout -------------------------------------------------------------------

    def _lay_out_part(self) -> None:
        document = self._document = _PrintDocument(
            self, self._images, int(self._body.width()) - 2 * self._margin)
        document.setBaseUrl(self._base_url)
        self._filler = HtmlFiller(document)
        self._filler.fill_slices(
            self._parts[self._part], self._wrap, self._start_painting,
            more_to_come=True, on_slice=self._on_slice)
        frame = document.rootFrame().frameFormat()
        frame.setMargin(self._margin)
        document.rootFrame().setFrameFormat(frame)
        if self._used:
            # A margin would not do: Qt leaves it out at the top of a page.
            QTextCursor(document.begin()).insertBlock()
            spacer = QTextBlockFormat()
            spacer.setLineHeight(
                max(1.0, self._used - self._margin), QTextBlockFormat.LineHeightTypes.FixedHeight.value)
            QTextCursor(document.begin()).setBlockFormat(spacer)
        document.setPageSize(self._body.size())
        self._filler.finish()

    def _on_slice(self, placed: int) -> None:
        document = self._document
        if document is None:
            return
        # Qt puts layout off until somebody asks, and would then do all of it at once.
        document.documentLayout().blockBoundingRect(document.lastBlock())
        total = sum(map(len, self._parts))
        self.progressed.emit(100 * (self._slices_done + placed) // max(1, total))

    def _start_painting(self) -> None:
        self._page = 0
        self._pages = self._document.pageCount() if self._document is not None else 0
        self._timer.start(0)

    # -- pages --------------------------------------------------------------------

    def _paint_some(self) -> None:
        painter = self._painter
        if painter is None or not self._pages:
            return
        deadline = time.perf_counter() + _BUDGET_S
        while self._page < self._pages:
            if self._page or (self._part and not self._used):
                if not self._next_sheet(painter):
                    self._end(False)
                    return
            self._paint_page(painter, self._page)
            self._page += 1
            if time.perf_counter() >= deadline:
                break
        if self._page >= self._pages:
            self._finish_part(painter)

    def _finish_part(self, painter: QPainter) -> None:
        self._timer.stop()
        self._slices_done += len(self._parts[self._part])
        document = self._document
        if document is not None:
            end = document.documentLayout().blockBoundingRect(document.lastBlock()).bottom()
            self._used = end - (self._pages - 1) * self._body.height()
            if self._used > _FULL_PAGE * self._body.height():
                self._used = 0.0
        self._drop_document()
        self._part += 1
        if self._part < len(self._parts):
            self._lay_out_part()
            return
        self._paint_number(painter)
        self._end(painter.end())

    def _next_sheet(self, painter: QPainter) -> bool:
        self._paint_number(painter)
        self._number += 1
        return self._writer.newPage()

    def _paint_page(self, painter: QPainter, index: int) -> None:
        top = index * self._body.height()
        # What the previous part left on its last page stays.
        kept = self._used if index == 0 else 0.0
        view = QRectF(0, top + kept, self._body.width(), self._body.height() - kept)
        document = self._document
        if document is None:
            return
        painter.save()
        self._scale(painter)
        painter.translate(0, -top)
        painter.setClipRect(view)
        context = QAbstractTextDocumentLayout.PaintContext()
        context.clip = view  # type: ignore[attr-defined]
        palette = QPalette(context.palette)  # type: ignore[attr-defined]
        palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black)
        context.palette = palette  # type: ignore[attr-defined]
        document.documentLayout().draw(painter, context)
        painter.restore()

    def _paint_number(self, painter: QPainter) -> None:
        painter.save()
        self._scale(painter)
        font = QFont()
        font.setPixelSize(_PAGE_NUMBER_PIXELS)
        painter.setFont(font)
        text = str(self._number)
        painter.drawText(QPointF(
            self._body.width() - self._margin - QFontMetricsF(font).horizontalAdvance(text),
            self._body.height() - self._margin / 2), text)
        painter.restore()

    def _scale(self, painter: QPainter) -> None:
        scale = self._writer.logicalDpiX() / _PIXELS_PER_INCH
        painter.scale(scale, scale)

    # -- the end --------------------------------------------------------------------

    def _end(self, success: bool) -> None:
        self._stop()
        if success:
            try:
                success = os.path.getsize(self._partial) > 0
                os.replace(self._partial, self._path)
            except OSError as error:
                _log.warning("Could not write %s: %s", self._path, error)
                success = False
        if not success:
            self._remove_partial()
        self.finished.emit(success)

    def _stop(self) -> None:
        self._timer.stop()
        self._drop_document()
        painter, self._painter = self._painter, None
        if painter is not None and painter.isActive():
            painter.end()

    def _drop_document(self) -> None:
        self._pages = 0
        filler, self._filler = self._filler, None
        document, self._document = self._document, None
        if filler is not None:
            filler.cancel()
        if document is not None:
            document.deleteLater()

    def _remove_partial(self) -> None:
        try:
            os.remove(self._partial)
        except OSError:  # it may never have been created
            pass
