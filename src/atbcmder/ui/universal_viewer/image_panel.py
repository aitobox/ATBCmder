"""
ImagePanel — Universal viewer panel for image files.
Displays PNG, JPG, WEBP, GIF, SVG, BMP, ICO and other image formats.
"""
from __future__ import annotations

import os
from typing import Any, Dict

from PySide6.QtCore import Qt, QSize, QTimer, QRectF
from PySide6.QtGui import (
    QPixmap, QImageReader, QWheelEvent, QMovie,
    QPainter, QBrush, QColor, QResizeEvent
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QPushButton, QDialog, QTableWidget, QTableWidgetItem, QHeaderView
)

from .base_panel import BaseViewerPanel
from atbcmder.core.i18n import tr
from atbcmder.core.thumbnail_manager import SUPPORTED_EXTENSIONS

try:
    from PIL import Image, ExifTags
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False


IMAGE_EXTENSIONS = frozenset(
    SUPPORTED_EXTENSIONS | {".ico", ".jfif", ".webp", ".svg", ".bmp", ".gif", ".png", ".jpg", ".jpeg", ".tiff"}
)


class InteractiveImageView(QGraphicsView):
    """A QGraphicsView that supports zooming, panning, and transformations."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scene_obj = QGraphicsScene(self)
        self.setScene(self.scene_obj)

        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(Qt.GlobalColor.black)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._pixmap_item: QGraphicsPixmapItem | None = None
        self._image_stretch: bool = False
        self._image_stretch_only_large: bool = True
        self._image_center: bool = True
        self._image_show_transparency: bool = False

        self.apply_viewer_settings()

    @staticmethod
    def _checker_brush() -> QBrush:
        """Create a transparency checkerboard pattern."""
        pm = QPixmap(16, 16)
        pm.fill(QColor(240, 240, 240))
        p = QPainter(pm)
        p.fillRect(0, 0, 8, 8, QColor(200, 200, 200))
        p.fillRect(8, 8, 8, 8, QColor(200, 200, 200))
        p.end()
        return QBrush(pm)

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Apply viewer options (stretch, center, transparency) from config."""
        if cfg is None:
            try:
                from ...core.config import Config
                cfg = Config()
            except Exception:
                cfg = None
        if cfg is None:
            return

        self._image_stretch = bool(cfg.get("viewer", "image_stretch", default=False))
        self._image_stretch_only_large = bool(cfg.get("viewer", "image_stretch_only_large", default=True))
        self._image_center = bool(cfg.get("viewer", "image_center", default=True))
        self._image_show_transparency = bool(cfg.get("viewer", "image_show_transparency", default=False))

        align = (
            Qt.AlignmentFlag.AlignCenter
            if self._image_center
            else (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        )
        self.setAlignment(align)

        if self._image_show_transparency:
            self.setBackgroundBrush(self._checker_brush())
        else:
            self.setBackgroundBrush(Qt.GlobalColor.black)

        if self.has_image():
            self.apply_stretch_mode()

    def apply_stretch_mode(self) -> None:
        """Apply stretch / fit / 1:1 depending on configuration and image size."""
        if not self.has_image():
            return
        rect = self.scene_obj.sceneRect()
        pw = rect.width()
        ph = rect.height()
        vw = self.viewport().width()
        vh = self.viewport().height()

        if pw <= 0 or ph <= 0 or vw <= 0 or vh <= 0:
            return

        if self._image_stretch:
            self.fit_to_window()
        elif self._image_stretch_only_large:
            if pw > vw or ph > vh:
                self.fit_to_window()
            else:
                self.zoom_1_to_1()
        else:
            self.zoom_1_to_1()

    def clear_image(self) -> None:
        """Release scene-owned pixels and invalidate the corresponding item reference."""
        self._pixmap_item = None
        self.scene_obj.clear()
        self.scene_obj.setSceneRect(QRectF())

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self.clear_image()
        self._pixmap_item = self.scene_obj.addPixmap(pixmap)
        self.scene_obj.setSceneRect(QRectF(pixmap.rect()))
        self.apply_stretch_mode()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._image_stretch or self._image_stretch_only_large:
            self.apply_stretch_mode()

    def has_image(self) -> bool:
        return self._pixmap_item is not None

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self.has_image():
            return
        # Zoom in/out
        zoom_in_factor = 1.15
        zoom_out_factor = 1.0 / zoom_in_factor
        
        # Save the scene pos
        old_pos = self.mapToScene(event.position().toPoint())
        
        if event.angleDelta().y() > 0:
            zoom_factor = zoom_in_factor
        else:
            zoom_factor = zoom_out_factor

        self.scale(zoom_factor, zoom_factor)

        # Get the new position
        new_pos = self.mapToScene(event.position().toPoint())
        
        # Move scene to old position
        delta = new_pos - old_pos
        self.translate(delta.x(), delta.y())

    def fit_to_window(self) -> None:
        if not self.has_image():
            return
        self.fitInView(self.scene_obj.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def zoom_1_to_1(self) -> None:
        if not self.has_image():
            return
        self.resetTransform()
        
    def zoom_in(self) -> None:
        self.scale(1.15, 1.15)
        
    def zoom_out(self) -> None:
        self.scale(1.0 / 1.15, 1.0 / 1.15)

    def rotate_image(self, angle: float) -> None:
        if not self.has_image():
            return
        self.rotate(angle)

    def flip_image(self, horizontal: bool, vertical: bool) -> None:
        if not self.has_image():
            return
        sx = -1.0 if horizontal else 1.0
        sy = -1.0 if vertical else 1.0
        self.scale(sx, sy)


class ExifDialog(QDialog):
    """Dialog to display EXIF metadata."""

    def __init__(self, metadata: Dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("EXIF Metadata"))
        self.resize(400, 500)
        layout = QVBoxLayout(self)

        self.table = QTableWidget(self)
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)

        self.table.setRowCount(len(metadata))
        for row, (key, val) in enumerate(metadata.items()):
            self.table.setItem(row, 0, QTableWidgetItem(str(key)))
            self.table.setItem(row, 1, QTableWidgetItem(str(val)))

        layout.addWidget(self.table)


class ImagePanel(BaseViewerPanel):
    """Panel for viewing image files."""

    SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self.metadata: Dict[str, Any] = {}
        self.slideshow_timer = QTimer(self)
        self.slideshow_timer.setInterval(3000)  # 3 seconds default
        self.slideshow_timer.timeout.connect(self._on_slideshow_timeout)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Main interactive view
        self.view = InteractiveImageView(self)
        layout.addWidget(self.view)

        # Toolbar overlay
        self.toolbar = QWidget(self.view)
        self.toolbar.setStyleSheet("background-color: rgba(40, 40, 40, 200); border-radius: 8px;")
        t_layout = QHBoxLayout(self.toolbar)
        t_layout.setContentsMargins(10, 5, 10, 5)
        
        btn_style = "QPushButton { color: white; background: transparent; font-size: 14px; padding: 4px; } QPushButton:hover { background-color: rgba(255, 255, 255, 50); border-radius: 4px; }"

        # Toolbar actions
        self.btn_zoom_out = QPushButton("➖", self.toolbar)
        self.btn_zoom_out.setToolTip(tr("Zoom Out"))
        self.btn_zoom_out.setStyleSheet(btn_style)
        self.btn_zoom_out.clicked.connect(self.view.zoom_out)
        
        self.btn_zoom_in = QPushButton("➕", self.toolbar)
        self.btn_zoom_in.setToolTip(tr("Zoom In"))
        self.btn_zoom_in.setStyleSheet(btn_style)
        self.btn_zoom_in.clicked.connect(self.view.zoom_in)
        
        self.btn_1to1 = QPushButton("1:1", self.toolbar)
        self.btn_1to1.setToolTip(tr("Original Size"))
        self.btn_1to1.setStyleSheet(btn_style)
        self.btn_1to1.clicked.connect(self.view.zoom_1_to_1)
        
        self.btn_fit = QPushButton("⛶", self.toolbar)
        self.btn_fit.setToolTip(tr("Fit to Window"))
        self.btn_fit.setStyleSheet(btn_style)
        self.btn_fit.clicked.connect(self.view.fit_to_window)
        
        self.btn_rot_l = QPushButton("↺", self.toolbar)
        self.btn_rot_l.setToolTip(tr("Rotate Left"))
        self.btn_rot_l.setStyleSheet(btn_style)
        self.btn_rot_l.clicked.connect(lambda: self.view.rotate_image(-90))
        
        self.btn_rot_r = QPushButton("↻", self.toolbar)
        self.btn_rot_r.setToolTip(tr("Rotate Right"))
        self.btn_rot_r.setStyleSheet(btn_style)
        self.btn_rot_r.clicked.connect(lambda: self.view.rotate_image(90))
        
        self.btn_flip_h = QPushButton("↔", self.toolbar)
        self.btn_flip_h.setToolTip(tr("Flip Horizontal"))
        self.btn_flip_h.setStyleSheet(btn_style)
        self.btn_flip_h.clicked.connect(lambda: self.view.flip_image(True, False))
        
        self.btn_play = QPushButton("▶", self.toolbar)
        self.btn_play.setToolTip(tr("Play/Pause Slideshow"))
        self.btn_play.setStyleSheet(btn_style)
        self.btn_play.clicked.connect(self.toggle_slideshow)
        
        self.btn_exif = QPushButton("ℹ️", self.toolbar)
        self.btn_exif.setToolTip(tr("EXIF Metadata"))
        self.btn_exif.setStyleSheet(btn_style)
        self.btn_exif.clicked.connect(self.show_exif)

        for btn in [self.btn_zoom_out, self.btn_zoom_in, self.btn_1to1, self.btn_fit, 
                    self.btn_rot_l, self.btn_rot_r, self.btn_flip_h, self.btn_play, self.btn_exif]:
            t_layout.addWidget(btn)
        
        self.toolbar.hide() # Initial hide

        # Info bar at bottom
        self.info_lbl = QLabel(self)
        self.info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_lbl.setStyleSheet(
            "background-color: rgba(0, 0, 0, 0.05); padding: 4px; font-size: 11px; color: gray;"
        )

        layout.addWidget(self.info_lbl)

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Apply viewer settings to image view."""
        self.view.apply_viewer_settings(cfg)

    def load(self, filepath: str) -> None:
        self.filepath = filepath
        self.metadata.clear()
        
        if hasattr(self, '_movie') and self._movie:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None

        self.view.clear_image()
        self._is_loaded = False
        self.info_lbl.clear()

        from ...core.config import Config
        cfg = Config()
        exif_rotate = bool(cfg.get("viewer", "image_exif_rotate", default=True))

        reader = QImageReader(filepath)
        reader.setAutoTransform(exif_rotate)  # Auto-apply EXIF orientation if enabled
        
        if reader.supportsAnimation():
            self._movie = QMovie(filepath)
            if not self._movie.isValid():
                self._movie.deleteLater()
                self._movie = None
                self.info_lbl.setText(tr("Could not load image file."))
                return
            self._movie.frameChanged.connect(self._on_movie_frame)
            self._is_loaded = True
            self._movie.start()
            self._extract_metadata()
        else:
            img = reader.read()

            if img.isNull():
                self.info_lbl.setText(tr("Could not load image file."))
                self._is_loaded = False
                return

            pixmap = QPixmap.fromImage(img)
            self.view.set_pixmap(pixmap)
            self._is_loaded = True
            
            self._extract_metadata()
            self._update_info_label(pixmap.width(), pixmap.height())

    def _on_movie_frame(self, frame_number: int) -> None:
        if not hasattr(self, '_movie') or not self._movie:
            return
        pixmap = self._movie.currentPixmap()
        if pixmap.isNull():
            return
        
        if not self.view.has_image():
            self.view.set_pixmap(pixmap)
            self._update_info_label(pixmap.width(), pixmap.height())
        else:
            if self.view._pixmap_item:
                self.view._pixmap_item.setPixmap(pixmap)

    def _extract_metadata(self) -> None:
        if not HAS_PILLOW or not self.filepath:
            return
        try:
            with Image.open(self.filepath) as img:
                self.metadata["Format"] = img.format
                self.metadata["Mode"] = img.mode
                self.metadata["Size"] = f"{img.width} x {img.height}"
                info = img.getexif()
                if info:
                    for tag, value in info.items():
                        decoded = ExifTags.TAGS.get(tag, tag)
                        if isinstance(value, bytes):
                            continue # Skip binary data
                        self.metadata[decoded] = value
        except Exception:
            pass # Ignore PIL parsing errors

    def _update_info_label(self, w: int, h: int) -> None:
        if not self._is_loaded:
            return
        file_size = os.path.getsize(self.filepath) if self.filepath and os.path.exists(self.filepath) else 0
        size_mb = file_size / (1024 * 1024)
        self.info_lbl.setText(f"{w} × {h} px | {size_mb:.2f} {tr('MB')} ({file_size:,} {tr('bytes')})")
        
        # Hide EXIF button if no metadata (other than format/mode/size)
        has_exif = len(self.metadata) > 3
        self.btn_exif.setVisible(has_exif)

    def show_exif(self) -> None:
        if not self.metadata:
            return
        dialog = ExifDialog(self.metadata, self)
        dialog.exec()

    def retranslate_ui(self) -> None:
        if not self._is_loaded and not self.filepath:
            return
        if not self._is_loaded:
            self.info_lbl.setText(tr("Could not load image file."))
        
        self.btn_zoom_out.setToolTip(tr("Zoom Out"))
        self.btn_zoom_in.setToolTip(tr("Zoom In"))
        self.btn_1to1.setToolTip(tr("Original Size"))
        self.btn_fit.setToolTip(tr("Fit to Window"))
        self.btn_rot_l.setToolTip(tr("Rotate Left"))
        self.btn_rot_r.setToolTip(tr("Rotate Right"))
        self.btn_flip_h.setToolTip(tr("Flip Horizontal"))
        self.btn_play.setToolTip(tr("Play/Pause Slideshow"))
        self.btn_exif.setToolTip(tr("EXIF Metadata"))

        if self._is_loaded and self.view.has_image():
            if hasattr(self, '_movie') and self._movie:
                w, h = self._movie.currentPixmap().width(), self._movie.currentPixmap().height()
            else:
                w, h = self.view._pixmap_item.pixmap().width(), self.view._pixmap_item.pixmap().height()
            self._update_info_label(w, h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Re-center toolbar overlay at the bottom of the view
        tb_w = self.toolbar.sizeHint().width()
        tb_h = self.toolbar.sizeHint().height()
        x = (self.view.width() - tb_w) // 2
        y = self.view.height() - tb_h - 20
        self.toolbar.setGeometry(x, y, tb_w, tb_h)

    def enterEvent(self, event) -> None:
        if self._is_loaded:
            self.toolbar.show()
        super().enterEvent(event)
        
    def leaveEvent(self, event) -> None:
        self.toolbar.hide()
        super().leaveEvent(event)

    def toggle_slideshow(self) -> None:
        if self.slideshow_timer.isActive():
            self.slideshow_timer.stop()
            self.btn_play.setText("▶")
        else:
            self.slideshow_timer.start()
            self.btn_play.setText("⏸")
            
    def _on_slideshow_timeout(self) -> None:
        self.request_next_file.emit()

    def cleanup(self) -> None:
        self.slideshow_timer.stop()
        if hasattr(self, '_movie') and self._movie:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None
        self.view.clear_image()
        self._is_loaded = False
