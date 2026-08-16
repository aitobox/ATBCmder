"""
ImagePanel — Universal viewer panel for image files.
Displays PNG, JPG, WEBP, GIF, SVG, BMP, ICO and other image formats.
"""
from __future__ import annotations

import os
from pathlib import Path
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QScrollArea, QFrame

from .base_panel import BaseViewerPanel
from atbcmder.core.i18n import tr
from atbcmder.core.thumbnail_manager import SUPPORTED_EXTENSIONS

IMAGE_EXTENSIONS = frozenset(
    SUPPORTED_EXTENSIONS | {".ico", ".jfif", ".webp", ".svg", ".bmp", ".gif", ".png", ".jpg", ".jpeg", ".tiff"}
)


class ImagePanel(BaseViewerPanel):
    """Panel for viewing image files."""

    SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._pixmap: QPixmap | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Image display container
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.img_label = QLabel(self.scroll_area)
        self.img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img_label.setScaledContents(False)
        self.scroll_area.setWidget(self.img_label)

        # Info bar at bottom
        self.info_lbl = QLabel(self)
        self.info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_lbl.setStyleSheet(
            "background-color: rgba(0, 0, 0, 0.05); padding: 4px; font-size: 11px; color: gray;"
        )

        layout.addWidget(self.scroll_area)
        layout.addWidget(self.info_lbl)

    def load(self, filepath: str) -> None:
        self.filepath = filepath
        self._pixmap = QPixmap(filepath)

        if self._pixmap.isNull():
            self.img_label.setText(tr("Could not load image file."))
            self.info_lbl.setText("")
            self._is_loaded = False
            return

        self._is_loaded = True
        self._update_info_label()
        self._update_image_display()

    def _update_info_label(self) -> None:
        if not self._is_loaded or not self._pixmap or self._pixmap.isNull():
            return
        w, h = self._pixmap.width(), self._pixmap.height()
        file_size = os.path.getsize(self.filepath) if self.filepath and os.path.exists(self.filepath) else 0
        size_mb = file_size / (1024 * 1024)
        self.info_lbl.setText(f"{w} × {h} px | {size_mb:.2f} MB ({file_size:,} bytes)")

    def retranslate_ui(self) -> None:
        if not self._is_loaded and not self.filepath:
            return
        if not self._is_loaded:
            self.img_label.setText(tr("Could not load image file."))
        else:
            self._update_info_label()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._is_loaded:
            self._update_image_display()

    def _update_image_display(self) -> None:
        if not self._pixmap or self._pixmap.isNull():
            return

        avail_size = self.scroll_area.size()
        w = max(10, avail_size.width() - 10)
        h = max(10, avail_size.height() - 10)

        if self._pixmap.width() > w or self._pixmap.height() > h:
            scaled = self._pixmap.scaled(
                QSize(w, h),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.img_label.setPixmap(scaled)
        else:
            self.img_label.setPixmap(self._pixmap)

    def cleanup(self) -> None:
        self.img_label.clear()
        self._pixmap = None
        self._is_loaded = False
