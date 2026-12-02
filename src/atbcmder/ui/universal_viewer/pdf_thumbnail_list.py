"""Thumbnail sidebar widget for visual page navigation in PDF viewer.

Renders visible thumbnails lazily with an LRU cache and dispatches real PDF
files to background ``QThreadPool`` workers at Retina/DPR-scaled resolution
with generation-based cancellation and graceful synchronous fallback.
"""
from __future__ import annotations

import logging
import os
from collections import OrderedDict
from typing import Optional

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QHideEvent,
    QIcon,
    QImage,
    QPainter,
    QPixmap,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QWidget

from atbcmder.core.theme_metrics import space
from atbcmder.ui.theme_binding import bind_style

_log = logging.getLogger(__name__)

try:
    from PySide6.QtPdf import QPdfDocument
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False


class _ThumbnailSignals(QObject):
    """Signals emitted by :class:`_ThumbnailRenderRunnable`."""

    #: (generation, page, QImage)
    rendered = Signal(int, int, object)


class _ThumbnailRenderRunnable(QRunnable):
    """Render one PDF page thumbnail on a QThreadPool worker using a worker-local QPdfDocument."""

    def __init__(
        self,
        generation: int,
        page: int,
        filepath: str,
        password: str,
        logical_size: QSize,
        dpr: float,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _ThumbnailSignals()
        self._generation = generation
        self._page = page
        self._filepath = filepath
        self._password = password
        self._logical_size = logical_size
        self._dpr = max(1.0, float(dpr))

    def run(self) -> None:
        img = QImage()
        if QTPDF_AVAILABLE and self._filepath and os.path.isfile(self._filepath):
            worker_doc = QPdfDocument()
            try:
                if self._password:
                    worker_doc.setPassword(self._password)
                worker_doc.load(self._filepath)
                if 0 <= self._page < worker_doc.pageCount():
                    pixel_w = max(1, int(round(self._logical_size.width() * self._dpr)))
                    pixel_h = max(1, int(round(self._logical_size.height() * self._dpr)))
                    img = worker_doc.render(self._page, QSize(pixel_w, pixel_h))
                    if not img.isNull():
                        img.setDevicePixelRatio(self._dpr)
            except Exception as exc:
                _log.debug("Off-thread PDF thumbnail render failed for page %d: %s", self._page, exc)
                img = QImage()
            finally:
                try:
                    worker_doc.close()
                except Exception as exc:  # best-effort worker QPdfDocument close on teardown
                    _log.debug("Failed to close worker QPdfDocument: %s", exc)
        self.signals.rendered.emit(self._generation, self._page, img)


class PdfThumbnailList(QListWidget):
    """Visual page thumbnails list with lazy visible-only rendering and bounded LRU cache."""

    pageSelected = Signal(int)

    THUMBNAIL_WIDTH = 130
    THUMBNAIL_HEIGHT = 170
    MAX_CACHE_SIZE = 100

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.doc: Optional[QPdfDocument] = None
        self._filepath: str = ""
        self._password: str = ""
        self._generation: int = 0
        self._in_flight: set[int] = set()
        self._active_signals: dict[tuple[int, int], QObject] = {}
        self._cache: OrderedDict[int, QPixmap] = OrderedDict()
        self._render_queue: list[int] = []
        self._placeholder_icon: Optional[QIcon] = None
        self._is_rendering = False
        self._suppress_signal = False

        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(self.THUMBNAIL_WIDTH, self.THUMBNAIL_HEIGHT))
        self.setGridSize(QSize(self.THUMBNAIL_WIDTH + 20, self.THUMBNAIL_HEIGHT + 35))
        self.setMovement(QListWidget.Movement.Static)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSpacing(space("md"))
        self.setWordWrap(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        bind_style(self, """
            QListWidget {{
                background-color: transparent;
                border: none;
            }}
            QListWidget::item {{
                border-radius: 4px;
                padding: 4px;
                border: 1px solid transparent;
            }}
            QListWidget::item:hover {{
                background-color: rgba(128, 128, 128, 0.15);
                border: 1px solid rgba(128, 128, 128, 0.3);
            }}
            QListWidget::item:selected {{
                background-color: {selection_tint};
                border: 2px solid {selection};
                color: palette(text);
            }}
        """)

        self.itemClicked.connect(self._on_item_clicked)
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)

        # Batch rendering timer
        self._render_timer = QTimer(self)
        self._render_timer.setInterval(20)
        self._render_timer.timeout.connect(self._process_render_batch)

    def setDocument(
        self,
        doc: Optional[QPdfDocument],
        filepath: str = "",
        password: str = "",
    ) -> None:
        """Set the QPdfDocument and populate lightweight placeholders lazily."""
        self._generation += 1
        self._render_timer.stop()
        self.clear()
        self._cache.clear()
        self._render_queue.clear()
        self._in_flight.clear()
        self._active_signals.clear()
        self.doc = doc
        self._filepath = filepath if (filepath and os.path.isfile(filepath)) else ""
        self._password = password

        if not doc or not QTPDF_AVAILABLE:
            return

        page_count = doc.pageCount()
        if self._placeholder_icon is None:
            self._placeholder_icon = QIcon(self._create_placeholder_pixmap())

        for page in range(page_count):
            item = QListWidgetItem(self)
            item.setText(f"{page + 1}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            item.setIcon(self._placeholder_icon)
            item.setData(Qt.ItemDataRole.UserRole, page)
            self.addItem(item)

        if page_count > 0 and self.isVisible():
            self._schedule_visible_renders()

    def _create_placeholder_pixmap(self) -> QPixmap:
        """Create a lightweight blank page placeholder."""
        pixmap = QPixmap(self.THUMBNAIL_WIDTH, self.THUMBNAIL_HEIGHT)
        pixmap.fill(QColor(245, 245, 245))
        p = QPainter(pixmap)
        p.setPen(QColor(210, 210, 210))
        p.drawRect(0, 0, self.THUMBNAIL_WIDTH - 1, self.THUMBNAIL_HEIGHT - 1)
        p.end()
        return pixmap

    def _target_logical_size(self, page: int) -> QSize:
        """Calculate proportional logical thumbnail size clamped >= 1."""
        if self.doc is not None:
            pt_size = self.doc.pagePointSize(page)
            if pt_size and pt_size.width() > 0 and pt_size.height() > 0:
                aspect = pt_size.width() / pt_size.height()
                if aspect > 1.0:
                    target_w = max(1, self.THUMBNAIL_WIDTH)
                    target_h = max(1, int(target_w / aspect))
                else:
                    target_h = max(1, self.THUMBNAIL_HEIGHT)
                    target_w = max(1, int(target_h * aspect))
                return QSize(target_w, target_h)
        return QSize(max(1, self.THUMBNAIL_WIDTH), max(1, self.THUMBNAIL_HEIGHT))

    def _visible_page_indices(self) -> list[int]:
        """Return page indices currently visible inside the viewport."""
        total = self.count()
        if not self.doc or not self.isVisible() or total == 0:
            return []

        vp = self.viewport()
        vp_rect = vp.rect() if vp is not None else self.rect()
        if vp_rect.isEmpty():
            return []

        grid = self.gridSize()
        grid_w = max(1, grid.width())
        grid_h = max(1, grid.height() + self.spacing())
        cols = max(1, vp_rect.width() // grid_w)
        scroll_y = self.verticalScrollBar().value()
        first_row = max(0, (scroll_y // grid_h) - 1)
        vis_rows = (vp_rect.height() // grid_h) + 3
        start_idx = max(0, first_row * cols)
        end_idx = min(total, (first_row + vis_rows) * cols)

        visible: list[int] = []
        for i in range(start_idx, end_idx):
            item = self.item(i)
            if item is None:
                continue
            rect = self.visualItemRect(item)
            if rect.isValid() and vp_rect.intersects(rect):
                page = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(page, int):
                    visible.append(page)

        if not visible and total > 0:
            fallback_end = min(total, start_idx + cols * max(1, (vp_rect.height() // grid_h) + 1))
            visible = list(range(start_idx, fallback_end))
        return visible

    def _schedule_visible_renders(self) -> None:
        """Queue uncached visible pages and start batched rendering while visible."""
        if not self.doc or not self.isVisible():
            self._render_timer.stop()
            self._render_queue.clear()
            return

        visible_pages = self._visible_page_indices()
        needed: list[int] = []
        for page in visible_pages:
            if page in self._cache:
                self._cache.move_to_end(page)
            elif page not in needed and page not in self._in_flight:
                needed.append(page)

        self._render_queue = needed
        if self._render_queue:
            if not self._render_timer.isActive():
                self._render_timer.start()
        else:
            self._render_timer.stop()

    def _can_render_off_thread(self) -> bool:
        """True when we have a real file on disk and a real QPdfDocument for worker-local rendering."""
        return bool(
            QTPDF_AVAILABLE
            and self._filepath
            and isinstance(self.doc, QPdfDocument)
            and os.path.isfile(self._filepath)
        )

    def _process_render_batch(self) -> None:
        """Render or dispatch a small batch of visible thumbnails per timer tick."""
        if not self.doc or not self._render_queue or not self.isVisible():
            self._render_timer.stop()
            return

        batch_size = 2
        for _ in range(batch_size):
            if not self._render_queue:
                break
            page = self._render_queue.pop(0)
            if self._can_render_off_thread():
                self._dispatch_async_thumbnail(page)
            else:
                self._render_page_thumbnail(page)

        if not self._render_queue:
            self._render_timer.stop()

    def _dispatch_async_thumbnail(self, page: int) -> None:
        """Dispatch an off-thread Retina thumbnail job to QThreadPool."""
        if page in self._cache or page in self._in_flight:
            return
        if not self.doc or page < 0 or page >= self.doc.pageCount():
            return
        dpr = max(1.0, float(self.devicePixelRatioF()))
        logical_size = self._target_logical_size(page)
        gen = self._generation
        self._in_flight.add(page)
        runnable = _ThumbnailRenderRunnable(
            generation=gen,
            page=page,
            filepath=self._filepath,
            password=self._password,
            logical_size=logical_size,
            dpr=dpr,
        )
        runnable.signals.rendered.connect(
            self._on_async_thumbnail_ready, Qt.ConnectionType.QueuedConnection
        )
        self._active_signals[(gen, page)] = runnable.signals
        QThreadPool.globalInstance().start(runnable)

    def _on_async_thumbnail_ready(self, generation: int, page: int, img_obj: object) -> None:
        self._active_signals.pop((generation, page), None)
        self._in_flight.discard(page)
        if generation != self._generation or not self.doc:
            return
        if isinstance(img_obj, QImage) and not img_obj.isNull():
            pixmap = self._frame_thumbnail_image(img_obj)
            self._store_thumbnail(page, pixmap)
        else:
            # Graceful fallback to synchronous render on main doc if worker failed
            self._render_page_thumbnail(page)

    def _frame_thumbnail_image(self, img: QImage) -> QPixmap:
        """Convert a rendered QImage into a DPR-preserving QPixmap with a subtle border."""
        dpr = max(1.0, float(img.devicePixelRatio()))
        pixmap = QPixmap.fromImage(img)
        pixmap.setDevicePixelRatio(dpr)
        logical_w = max(1, int(round(pixmap.width() / dpr)))
        logical_h = max(1, int(round(pixmap.height() / dpr)))
        p = QPainter(pixmap)
        p.setPen(QColor(180, 180, 180, 120))
        p.drawRect(0, 0, max(0, logical_w - 1), max(0, logical_h - 1))
        p.end()
        return pixmap

    def _store_thumbnail(self, page: int, pixmap: QPixmap) -> None:
        """Cache *pixmap* with LRU eviction and update the corresponding list item."""
        self._cache[page] = pixmap
        self._cache.move_to_end(page)
        max_entries = max(1, self.MAX_CACHE_SIZE)
        while len(self._cache) > max_entries:
            evicted_page, _ = self._cache.popitem(last=False)
            if 0 <= evicted_page < self.count() and self._placeholder_icon is not None:
                evicted_item = self.item(evicted_page)
                if evicted_item is not None:
                    evicted_item.setIcon(self._placeholder_icon)

        if 0 <= page < self.count():
            item = self.item(page)
            if item:
                item.setIcon(QIcon(pixmap))

    def _render_page_thumbnail(self, page: int) -> None:
        """Render a single page thumbnail synchronously and update its item with LRU eviction."""
        if not self.doc or page < 0 or page >= self.doc.pageCount():
            return

        if page in self._cache:
            self._cache.move_to_end(page)
            pixmap = self._cache[page]
            if page < self.count():
                item = self.item(page)
                if item:
                    item.setIcon(QIcon(pixmap))
            return

        try:
            logical_size = self._target_logical_size(page)
            dpr = max(1.0, float(self.devicePixelRatioF()))
            pixel_w = max(1, int(round(logical_size.width() * dpr)))
            pixel_h = max(1, int(round(logical_size.height() * dpr)))
            img: QImage = self.doc.render(page, QSize(pixel_w, pixel_h))
            if not img.isNull():
                img.setDevicePixelRatio(dpr)
                pixmap = self._frame_thumbnail_image(img)
            else:
                pixmap = self._create_placeholder_pixmap()
        except Exception:
            pixmap = self._create_placeholder_pixmap()

        self._store_thumbnail(page, pixmap)

    def _on_scroll(self) -> None:
        """Schedule lazy rendering for newly visible thumbnails on scroll."""
        if self.isVisible():
            self._schedule_visible_renders()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self.doc and self.count() > 0:
            self._schedule_visible_renders()

    def hideEvent(self, event: QHideEvent) -> None:
        self._generation += 1
        self._render_timer.stop()
        self._render_queue.clear()
        self._in_flight.clear()
        super().hideEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.isVisible() and self.doc and self.count() > 0:
            self._schedule_visible_renders()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        if self._suppress_signal:
            return
        page = item.data(Qt.ItemDataRole.UserRole)
        if page is not None:
            self.pageSelected.emit(page)

    def setCurrentPage(self, page: int) -> None:
        """Update selected thumbnail matching current page in view."""
        if 0 <= page < self.count():
            item = self.item(page)
            if item and not item.isSelected():
                self._suppress_signal = True
                self.setCurrentItem(item)
                self.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)
                self._suppress_signal = False
                if self.isVisible():
                    self._schedule_visible_renders()
