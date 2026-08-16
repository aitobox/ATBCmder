"""Thumbnail sidebar widget for visual page navigation in PDF viewer."""
from __future__ import annotations

from typing import Optional, Dict
from PySide6.QtWidgets import (
    QListWidget, QListWidgetItem, QAbstractItemView, QWidget
)
from PySide6.QtCore import Qt, Signal, QSize, QTimer
from PySide6.QtGui import QIcon, QPixmap, QImage, QPainter, QColor

from atbcmder.core.i18n import tr

try:
    from PySide6.QtPdf import QPdfDocument
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False


class PdfThumbnailList(QListWidget):
    """Visual page thumbnails list with lazy asynchronous/batched rendering."""

    pageSelected = Signal(int)

    THUMBNAIL_WIDTH = 130
    THUMBNAIL_HEIGHT = 170

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.doc: Optional[QPdfDocument] = None
        self._cache: Dict[int, QPixmap] = {}
        self._render_queue: list[int] = []
        self._is_rendering = False
        self._suppress_signal = False

        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(self.THUMBNAIL_WIDTH, self.THUMBNAIL_HEIGHT))
        self.setGridSize(QSize(self.THUMBNAIL_WIDTH + 20, self.THUMBNAIL_HEIGHT + 35))
        self.setMovement(QListWidget.Movement.Static)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSpacing(8)
        self.setWordWrap(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.setStyleSheet("""
            QListWidget {
                background-color: transparent;
                border: none;
            }
            QListWidget::item {
                border-radius: 4px;
                padding: 4px;
                border: 1px solid transparent;
            }
            QListWidget::item:hover {
                background-color: rgba(128, 128, 128, 0.15);
                border: 1px solid rgba(128, 128, 128, 0.3);
            }
            QListWidget::item:selected {
                background-color: rgba(41, 128, 185, 0.25);
                border: 2px solid #2980b9;
                color: palette(text);
            }
        """)

        self.itemClicked.connect(self._on_item_clicked)
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)

        # Batch rendering timer
        self._render_timer = QTimer(self)
        self._render_timer.setInterval(20)
        self._render_timer.timeout.connect(self._process_render_batch)

    def setDocument(self, doc: Optional[QPdfDocument]) -> None:
        """Set the QPdfDocument and generate thumbnail entries."""
        self._render_timer.stop()
        self.clear()
        self._cache.clear()
        self._render_queue.clear()
        self.doc = doc

        if not doc or not QTPDF_AVAILABLE:
            return

        page_count = doc.pageCount()
        placeholder = self._create_placeholder_pixmap()

        for page in range(page_count):
            item = QListWidgetItem(self)
            item.setText(f"{page + 1}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            item.setIcon(QIcon(placeholder))
            item.setData(Qt.ItemDataRole.UserRole, page)
            self.addItem(item)
            self._render_queue.append(page)

        if page_count > 0:
            self._render_timer.start()

    def _create_placeholder_pixmap(self) -> QPixmap:
        """Create a lightweight blank page placeholder."""
        pixmap = QPixmap(self.THUMBNAIL_WIDTH, self.THUMBNAIL_HEIGHT)
        pixmap.fill(QColor(245, 245, 245))
        p = QPainter(pixmap)
        p.setPen(QColor(210, 210, 210))
        p.drawRect(0, 0, self.THUMBNAIL_WIDTH - 1, self.THUMBNAIL_HEIGHT - 1)
        p.end()
        return pixmap

    def _process_render_batch(self) -> None:
        """Render a small batch of thumbnails per timer tick."""
        if not self.doc or not self._render_queue:
            self._render_timer.stop()
            return

        # Render up to 2 pages per tick for responsiveness
        batch_size = 2
        for _ in range(batch_size):
            if not self._render_queue:
                break
            page = self._render_queue.pop(0)
            self._render_page_thumbnail(page)

    def _render_page_thumbnail(self, page: int) -> None:
        """Render a single page thumbnail and update its QListWidgetItem."""
        if not self.doc or page >= self.doc.pageCount():
            return

        if page in self._cache:
            pixmap = self._cache[page]
        else:
            try:
                # Calculate proportional thumbnail size
                pt_size = self.doc.pagePointSize(page)
                if pt_size and pt_size.width() > 0 and pt_size.height() > 0:
                    aspect = pt_size.width() / pt_size.height()
                    if aspect > 1.0:
                        # Landscape
                        target_w = self.THUMBNAIL_WIDTH
                        target_h = int(target_w / aspect)
                    else:
                        # Portrait
                        target_h = self.THUMBNAIL_HEIGHT
                        target_w = int(target_h * aspect)
                else:
                    target_w, target_h = self.THUMBNAIL_WIDTH, self.THUMBNAIL_HEIGHT

                img: QImage = self.doc.render(page, QSize(target_w, target_h))
                if not img.isNull():
                    pixmap = QPixmap.fromImage(img)
                    # Add subtle border
                    p = QPainter(pixmap)
                    p.setPen(QColor(180, 180, 180, 120))
                    p.drawRect(0, 0, pixmap.width() - 1, pixmap.height() - 1)
                    p.end()
                else:
                    pixmap = self._create_placeholder_pixmap()
            except Exception:
                pixmap = self._create_placeholder_pixmap()

            self._cache[page] = pixmap

        if page < self.count():
            item = self.item(page)
            if item:
                item.setIcon(QIcon(pixmap))

    def _on_scroll(self) -> None:
        """Prioritize visible thumbnails on scroll."""
        # Find visible items and move them to front of queue
        visible_pages = []
        for i in range(self.count()):
            item = self.item(i)
            rect = self.visualItemRect(item)
            if self.viewport().rect().intersects(rect):
                page = item.data(Qt.ItemDataRole.UserRole)
                if page not in self._cache and page in self._render_queue:
                    visible_pages.append(page)

        for page in reversed(visible_pages):
            self._render_queue.remove(page)
            self._render_queue.insert(0, page)

        if visible_pages and not self._render_timer.isActive():
            self._render_timer.start()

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
