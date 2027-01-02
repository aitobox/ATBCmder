"""Pages next to the current one, rendered ahead so a page flip never shows a blank page."""
from __future__ import annotations

from collections import OrderedDict, deque
from typing import Iterable, Optional

from PySide6.QtCore import QObject, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPaintEvent
from PySide6.QtPdf import QPdfDocument, QPdfPageRenderer
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import QWidget

#: Pixels kept for pages that are rendered ahead.
PAGE_CACHE_BYTES = 96 * 1024 * 1024
#: How long a cached page covers the view while Qt renders the same page itself.
_COVER_MS = 600


def page_rect(view: QPdfView, doc: QPdfDocument, page: int) -> QRect:
    """Where *view* paints *page*, in viewport pixels (the layout QPdfView uses)."""
    count = doc.pageCount()
    if not 0 <= page < count:
        return QRect()
    margins, viewport = view.documentMargins(), view.viewport().size()
    screen = QGuiApplication.primaryScreen()
    resolution = screen.logicalDotsPerInch() / 72.0 if screen is not None else 1.0
    mode = view.zoomMode()

    def size_of(index: int) -> QSize:
        points = doc.pagePointSize(index)
        if mode == QPdfView.ZoomMode.Custom:
            return (points * resolution * view.zoomFactor()).toSize()
        size = (points * resolution).toSize()
        if size.isEmpty():
            return size
        if mode == QPdfView.ZoomMode.FitToWidth:
            return size * ((viewport.width() - margins.left() - margins.right()) / size.width())
        bounds = QSize(viewport.width() - margins.left() - margins.right(), viewport.height() - view.pageSpacing())
        return size.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio)

    single = view.pageMode() == QPdfView.PageMode.SinglePage
    sizes = [size_of(page)] if single else [size_of(index) for index in range(count)]
    size = sizes[0] if single else sizes[page]
    total_width = max(s.width() for s in sizes) + margins.left() + margins.right()
    top = margins.top()
    if not single:
        top += sum(s.height() + view.pageSpacing() for s in sizes[:page])
    left = (max(total_width, viewport.width()) - size.width()) // 2
    return QRect(
        left - view.horizontalScrollBar().value(), top - view.verticalScrollBar().value(),
        size.width(), size.height())


class PdfPagePrerenderer(QObject):
    """Renders requested pages one at a time into a bounded LRU cache."""

    def __init__(self, parent: Optional[QObject] = None, *, byte_budget: int = PAGE_CACHE_BYTES) -> None:
        super().__init__(parent)
        self._budget = byte_budget
        self._images: OrderedDict[tuple[int, int, int], QImage] = OrderedDict()
        self._bytes = 0
        self._queue: deque[tuple[int, QSize]] = deque()
        self._request_id = 0  # the render in flight, 0 for none
        self._renderer = QPdfPageRenderer(self)
        self._renderer.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
        self._renderer.pageRendered.connect(self._on_page_rendered)

    @property
    def is_running(self) -> bool:
        return self._request_id != 0

    @property
    def byte_size(self) -> int:
        return self._bytes

    def set_document(self, document: Optional[QPdfDocument]) -> None:
        self.clear()
        if self._renderer.document() is not document:
            self._renderer.setDocument(document)  # type: ignore[arg-type]

    def image(self, page: int, size: QSize) -> Optional[QImage]:
        """The cached rendering of *page* at exactly *size* device pixels."""
        return self._images.get((page, size.width(), size.height()))

    def request(self, pages: Iterable[tuple[int, QSize]]) -> None:
        """Render *pages* next; pages of earlier calls that have not started are dropped."""
        self._queue = deque(
            (page, size) for page, size in pages
            if not size.isEmpty() and size.width() * size.height() * 4 <= self._budget
            and self.image(page, size) is None)
        self._start_next()

    def clear(self) -> None:
        self._queue.clear()
        self._request_id = 0
        self._images.clear()
        self._bytes = 0

    def _start_next(self) -> None:
        if self._request_id or not self._queue:
            return
        page, size = self._queue.popleft()
        self._request_id = self._renderer.requestPage(page, size)
        if not self._request_id:  # the document is not ready; nothing to render ahead
            self._queue.clear()

    def _on_page_rendered(self, page: int, size: QSize, image: QImage, _options: object, request_id: int) -> None:
        if request_id != self._request_id:
            return  # rendered for a document that has been closed since
        self._request_id = 0
        if not image.isNull():
            self._images[(page, size.width(), size.height())] = image
            self._bytes += image.sizeInBytes()
            while self._bytes > self._budget:
                self._bytes -= self._images.popitem(last=False)[1].sizeInBytes()
        self._start_next()


class PdfPageCover(QWidget):
    """Paints cached pages over a QPdfView until the view has rendered them itself."""

    def __init__(self, view: QPdfView, pages: PdfPagePrerenderer) -> None:
        super().__init__(view.viewport())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._view = view
        self._pages = pages
        self._page = -1
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def target_size(self, page: int) -> QSize:
        """Device pixels *page* needs in the view right now."""
        document = self._view.document()
        if document is None:
            return QSize()
        return page_rect(self._view, document, page).size() * self._view.devicePixelRatioF()

    def show_page(self, page: int) -> bool:
        """Cover the view with *page* when it was rendered ahead; return True if it was."""
        if self._pages.image(page, self.target_size(page)) is None:
            self.dismiss()
            return False
        self._page = page
        self.setGeometry(self._view.viewport().rect())
        self.lower()  # selection highlights stay on top
        self.show()
        self.update()
        self._timer.start(_COVER_MS)
        return True

    def dismiss(self) -> None:
        self._timer.stop()
        self.hide()

    def paintEvent(self, event: QPaintEvent) -> None:
        document = self._view.document()
        if document is None:
            return
        image = self._pages.image(self._page, self.target_size(self._page))
        if image is None:  # zoomed or resized since
            return
        painter = QPainter(self)
        rect = page_rect(self._view, document, self._page)
        painter.fillRect(rect, Qt.GlobalColor.white)
        painter.drawImage(rect, image)
        painter.end()
