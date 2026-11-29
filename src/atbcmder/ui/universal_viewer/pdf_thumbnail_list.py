"""Thumbnail sidebar widget for visual page navigation in PDF viewer."""
from __future__ import annotations

from collections import OrderedDict
from typing import Optional
from PySide6.QtWidgets import (
    QListWidget, QListWidgetItem, QAbstractItemView, QWidget
)
from PySide6.QtCore import Qt, Signal, QSize, QTimer
from PySide6.QtGui import QIcon, QPixmap, QImage, QPainter, QColor, QShowEvent, QHideEvent, QResizeEvent

from atbcmder.ui.theme_binding import bind_style
from atbcmder.core.theme_metrics import space


try:
    from PySide6.QtPdf import QPdfDocument
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False


class PdfThumbnailList(QListWidget):
    """Visual page thumbnails list with lazy visible-only rendering and bounded LRU cache."""

    pageSelected = Signal(int)

    THUMBNAIL_WIDTH = 130
    THUMBNAIL_HEIGHT = 170
    MAX_CACHE_SIZE = 100

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.doc: Optional[QPdfDocument] = None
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

    def setDocument(self, doc: Optional[QPdfDocument]) -> None:
        """Set the QPdfDocument and populate lightweight placeholders lazily."""
        self._render_timer.stop()
        self.clear()
        self._cache.clear()
        self._render_queue.clear()
        self.doc = doc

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
            # Fallback before initial Qt layout pass completes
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
            elif page not in needed:
                needed.append(page)

        self._render_queue = needed
        if self._render_queue:
            if not self._render_timer.isActive():
                self._render_timer.start()
        else:
            self._render_timer.stop()

    def _process_render_batch(self) -> None:
        """Render a small batch of visible thumbnails per timer tick."""
        if not self.doc or not self._render_queue or not self.isVisible():
            self._render_timer.stop()
            return

        # Render up to 2 pages per tick for responsiveness
        batch_size = 2
        for _ in range(batch_size):
            if not self._render_queue:
                break
            page = self._render_queue.pop(0)
            self._render_page_thumbnail(page)

        if not self._render_queue:
            self._render_timer.stop()

    def _render_page_thumbnail(self, page: int) -> None:
        """Render a single page thumbnail and update its QListWidgetItem with LRU eviction."""
        if not self.doc or page < 0 or page >= self.doc.pageCount():
            return

        if page in self._cache:
            self._cache.move_to_end(page)
            pixmap = self._cache[page]
        else:
            try:
                # Calculate proportional thumbnail size clamped >= 1
                pt_size = self.doc.pagePointSize(page)
                if pt_size and pt_size.width() > 0 and pt_size.height() > 0:
                    aspect = pt_size.width() / pt_size.height()
                    if aspect > 1.0:
                        target_w = max(1, self.THUMBNAIL_WIDTH)
                        target_h = max(1, int(target_w / aspect))
                    else:
                        target_h = max(1, self.THUMBNAIL_HEIGHT)
                        target_w = max(1, int(target_h * aspect))
                else:
                    target_w, target_h = max(1, self.THUMBNAIL_WIDTH), max(1, self.THUMBNAIL_HEIGHT)

                img: QImage = self.doc.render(page, QSize(target_w, target_h))
                if not img.isNull():
                    pixmap = QPixmap.fromImage(img)
                    # Add subtle border
                    p = QPainter(pixmap)
                    p.setPen(QColor(180, 180, 180, 120))
                    p.drawRect(0, 0, max(0, pixmap.width() - 1), max(0, pixmap.height() - 1))
                    p.end()
                else:
                    pixmap = self._create_placeholder_pixmap()
            except Exception:
                pixmap = self._create_placeholder_pixmap()

            self._cache[page] = pixmap
            self._cache.move_to_end(page)
            max_entries = max(1, self.MAX_CACHE_SIZE)
            while len(self._cache) > max_entries:
                evicted_page, _ = self._cache.popitem(last=False)
                if 0 <= evicted_page < self.count() and self._placeholder_icon is not None:
                    evicted_item = self.item(evicted_page)
                    if evicted_item is not None:
                        evicted_item.setIcon(self._placeholder_icon)

        if page < self.count():
            item = self.item(page)
            if item:
                item.setIcon(QIcon(pixmap))

    def _on_scroll(self) -> None:
        """Schedule lazy rendering for newly visible thumbnails on scroll."""
        if self.isVisible():
            self._schedule_visible_renders()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self.doc and self.count() > 0:
            self._schedule_visible_renders()

    def hideEvent(self, event: QHideEvent) -> None:
        self._render_timer.stop()
        self._render_queue.clear()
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
