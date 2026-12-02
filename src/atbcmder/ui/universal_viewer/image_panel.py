"""
ImagePanel — Universal viewer panel for image files.
Displays PNG, JPG, WEBP, GIF, SVG, BMP, ICO and other image formats.
"""
from __future__ import annotations

import logging
import os
import stat
from typing import Any, Dict

from PySide6.QtCore import QByteArray, QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QBrush, QColor, QIcon, QImageReader, QMovie,
    QPainter, QPixmap, QResizeEvent, QWheelEvent,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QPushButton, QDialog, QTableWidget, QTableWidgetItem, QHeaderView
)

from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.thumbnail_manager import SUPPORTED_EXTENSIONS
from atbcmder.ui.utils import _is_dark_mode
from atbcmder.core.theme_metrics import font_px, insets

try:
    from PIL import Image, ExifTags
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

logger = logging.getLogger(__name__)


IMAGE_EXTENSIONS = frozenset(
    SUPPORTED_EXTENSIONS | {".ico", ".jfif", ".webp", ".svg", ".bmp", ".gif", ".png", ".jpg", ".jpeg", ".tiff"}
)

_IMAGE_TOOLBAR_SVGS: dict[str, str] = {
    "zoom_out": (
        '<circle cx="11" cy="11" r="8"/>'
        '<line x1="21" x2="16.65" y1="21" y2="16.65"/>'
        '<line x1="8" x2="14" y1="11" y2="11"/>'
    ),
    "zoom_in": (
        '<circle cx="11" cy="11" r="8"/>'
        '<line x1="21" x2="16.65" y1="21" y2="16.65"/>'
        '<line x1="11" x2="11" y1="8" y2="14"/>'
        '<line x1="8" x2="14" y1="11" y2="11"/>'
    ),
    "fit": (
        '<path d="M15 3h6v6"/><path d="m21 3-7 7"/>'
        '<path d="m3 21 7-7"/><path d="M9 21H3v-6"/>'
    ),
    "rotate_left": (
        '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
        '<path d="M3 3v5h5"/>'
    ),
    "rotate_right": (
        '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/>'
        '<path d="M21 3v5h-5"/>'
    ),
    "flip_h": (
        '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/>'
        '<path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>'
    ),
    "play": '<polygon points="6 3 20 12 6 21 6 3"/>',
    "pause": (
        '<rect x="6" y="4" width="4" height="16" rx="1"/>'
        '<rect x="14" y="4" width="4" height="16" rx="1"/>'
    ),
    "info": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="M12 16v-4"/><path d="M12 8h.01"/>'
    ),
}


def _render_monochrome_toolbar_icon(name: str, color: str, size: int = 16) -> QIcon:
    """Render a crisp monochrome Lucide vector icon tinted to *color*."""
    body = _IMAGE_TOOLBAR_SVGS.get(name, "")
    if not body:
        return QIcon()
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2.1" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    icon = QIcon()
    target_rect = QRectF(0, 0, size, size)
    for scale in (1, 2, 3):
        px = size * scale
        pm = QPixmap(px, px)
        pm.setDevicePixelRatio(scale)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        renderer.render(painter, target_rect)
        painter.end()
        icon.addPixmap(pm)
    return icon


def _panel_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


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

    MAX_RENDER_SIZE: int = 50 * 1024 * 1024
    SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS

    CAPABILITIES = ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self.metadata: Dict[str, Any] = {}
        self._error_kind: str = ""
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
        self.toolbar.setObjectName("ImageToolbar")
        self.toolbar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        t_layout = QHBoxLayout(self.toolbar)
        t_layout.setContentsMargins(*insets("md", "xs"))

        # Toolbar actions (monochrome vector icons + accessible names)
        self.btn_zoom_out = QPushButton("", self.toolbar)
        self.btn_zoom_out.setToolTip(tr("Zoom Out"))
        self.btn_zoom_out.setAccessibleName(tr("Zoom Out"))
        self.btn_zoom_out.clicked.connect(self.view.zoom_out)

        self.btn_zoom_in = QPushButton("", self.toolbar)
        self.btn_zoom_in.setToolTip(tr("Zoom In"))
        self.btn_zoom_in.setAccessibleName(tr("Zoom In"))
        self.btn_zoom_in.clicked.connect(self.view.zoom_in)

        self.btn_1to1 = QPushButton("1:1", self.toolbar)
        self.btn_1to1.setToolTip(tr("Original Size"))
        self.btn_1to1.setAccessibleName(tr("Original Size"))
        self.btn_1to1.clicked.connect(self.view.zoom_1_to_1)

        self.btn_fit = QPushButton("", self.toolbar)
        self.btn_fit.setToolTip(tr("Fit to Window"))
        self.btn_fit.setAccessibleName(tr("Fit to Window"))
        self.btn_fit.clicked.connect(self.view.fit_to_window)

        self.btn_rot_l = QPushButton("", self.toolbar)
        self.btn_rot_l.setToolTip(tr("Rotate Left"))
        self.btn_rot_l.setAccessibleName(tr("Rotate Left"))
        self.btn_rot_l.clicked.connect(lambda: self.view.rotate_image(-90))

        self.btn_rot_r = QPushButton("", self.toolbar)
        self.btn_rot_r.setToolTip(tr("Rotate Right"))
        self.btn_rot_r.setAccessibleName(tr("Rotate Right"))
        self.btn_rot_r.clicked.connect(lambda: self.view.rotate_image(90))

        self.btn_flip_h = QPushButton("", self.toolbar)
        self.btn_flip_h.setToolTip(tr("Flip Horizontal"))
        self.btn_flip_h.setAccessibleName(tr("Flip Horizontal"))
        self.btn_flip_h.clicked.connect(lambda: self.view.flip_image(True, False))

        self.btn_play = QPushButton("", self.toolbar)
        self.btn_play.setToolTip(tr("Play/Pause Slideshow"))
        self.btn_play.setAccessibleName(tr("Play/Pause Slideshow"))
        self.btn_play.clicked.connect(self.toggle_slideshow)

        self.btn_exif = QPushButton("", self.toolbar)
        self.btn_exif.setToolTip(tr("EXIF Metadata"))
        self.btn_exif.setAccessibleName(tr("EXIF Metadata"))
        self.btn_exif.clicked.connect(self.show_exif)

        for btn in [self.btn_zoom_out, self.btn_zoom_in, self.btn_1to1, self.btn_fit,
                    self.btn_rot_l, self.btn_rot_r, self.btn_flip_h, self.btn_play, self.btn_exif]:
            if btn is not self.btn_1to1:
                btn.setIconSize(QSize(16, 16))
            t_layout.addWidget(btn)

        self._toolbar_overflow = OverflowController(self.toolbar)
        self.toolbar.hide()  # Initial hide

        # Info bar at bottom
        self.info_lbl = QLabel(self)
        self.info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self.info_lbl)

        self._apply_theme()
        self.bind_theme(self._on_theme_changed)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        """Apply light/dark contrast styling and monochrome vector icons."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _panel_is_dark()
            if dark:
                icon_color = "#F5F5F7"
                tb_style = (
                    "QWidget#ImageToolbar { background-color: rgba(36, 36, 40, 225); "
                    "border: 1px solid rgba(255, 255, 255, 0.16); border-radius: 8px; }"
                )
                btn_style = (
                    "QPushButton { color: #F5F5F7; background: transparent; border: none; "
                    f"font-size: {font_px('body')}px; font-weight: 600; padding: 4px 6px; border-radius: 4px; }} "
                    "QPushButton:hover { background-color: rgba(255, 255, 255, 0.16); }"
                )
                info_style = (
                    f"background-color: rgba(255, 255, 255, 0.06); padding: 4px; font-size: {font_px('caption')}px; "
                    "color: #AEAEB2; border-top: 1px solid rgba(255, 255, 255, 0.10);"
                )
            else:
                icon_color = "#1C1C1E"
                tb_style = (
                    "QWidget#ImageToolbar { background-color: rgba(255, 255, 255, 235); "
                    "border: 1px solid rgba(0, 0, 0, 0.16); border-radius: 8px; }"
                )
                btn_style = (
                    "QPushButton { color: #1C1C1E; background: transparent; border: none; "
                    f"font-size: {font_px('body')}px; font-weight: 600; padding: 4px 6px; border-radius: 4px; }} "
                    "QPushButton:hover { background-color: rgba(0, 0, 0, 0.08); }"
                )
                info_style = (
                    f"background-color: rgba(0, 0, 0, 0.04); padding: 4px; font-size: {font_px('caption')}px; "
                    "color: #57606A; border-top: 1px solid rgba(0, 0, 0, 0.08);"
                )

            self._icon_color = icon_color
            if self.toolbar.styleSheet() != tb_style:
                self.toolbar.setStyleSheet(tb_style)
            if self.info_lbl.styleSheet() != info_style:
                self.info_lbl.setStyleSheet(info_style)

            play_key = "pause" if self.slideshow_timer.isActive() else "play"
            icon_map = [
                (self.btn_zoom_out, "zoom_out"),
                (self.btn_zoom_in, "zoom_in"),
                (self.btn_fit, "fit"),
                (self.btn_rot_l, "rotate_left"),
                (self.btn_rot_r, "rotate_right"),
                (self.btn_flip_h, "flip_h"),
                (self.btn_play, play_key),
                (self.btn_exif, "info"),
            ]
            if self.btn_1to1.styleSheet() != btn_style:
                self.btn_1to1.setStyleSheet(btn_style)
            for btn, icon_name in icon_map:
                if btn.styleSheet() != btn_style:
                    btn.setStyleSheet(btn_style)
                btn.setIcon(_render_monochrome_toolbar_icon(icon_name, icon_color, 16))
                btn.setIconSize(QSize(16, 16))
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Apply viewer settings to image view."""
        self.view.apply_viewer_settings(cfg)

    def load(self, filepath: str) -> None:
        self.filepath = filepath
        self.metadata.clear()
        self._error_kind = ""

        if hasattr(self, '_movie') and self._movie:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None

        self.view.clear_image()
        self._is_loaded = False
        self.info_lbl.clear()

        try:
            st = os.stat(filepath)
        except OSError:
            self._error_kind = "load_failed"
            self.info_lbl.setText(tr("Could not load image file."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._error_kind = "special_file"
            self.info_lbl.setText(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size > self.MAX_RENDER_SIZE:
            self._error_kind = "too_large"
            self.info_lbl.setText(f"{tr('Could not load image file.')} ({tr('Large File')})")
            return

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
                self._error_kind = "load_failed"
                self.info_lbl.setText(tr("Could not load image file."))
                return
            self._movie.frameChanged.connect(self._on_movie_frame)
            self._is_loaded = True
            self._movie.start()
            self._extract_metadata()
        else:
            img = reader.read()

            if img.isNull():
                self._error_kind = "load_failed"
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
        except Exception as exc:  # EXIF is optional; the image still shows.
            logger.debug("Failed to extract EXIF metadata: %s", exc)

    def _update_info_label(self, w: int, h: int) -> None:
        if not self._is_loaded:
            return
        file_size = os.path.getsize(self.filepath) if self.filepath and os.path.exists(self.filepath) else 0
        size_mb = file_size / (1024 * 1024)
        self.info_lbl.setText(f"{w} × {h} px | {size_mb:.2f} {tr('MB')} ({file_size:,} {tr('bytes')})")
        
        # Hide EXIF button if no metadata (other than format/mode/size)
        has_exif = len(self.metadata) > 3
        self.btn_exif.setVisible(has_exif)

    def zoom_in(self) -> None:
        self.view.zoom_in()

    def zoom_out(self) -> None:
        self.view.zoom_out()

    def reset_zoom(self) -> None:
        self.view.fit_to_window()

    def show_exif(self) -> None:
        if not self.metadata:
            return
        dialog = ExifDialog(self.metadata, self)
        dialog.exec()

    def retranslate_ui(self) -> None:
        buttons = [
            (self.btn_zoom_out, tr("Zoom Out")),
            (self.btn_zoom_in, tr("Zoom In")),
            (self.btn_1to1, tr("Original Size")),
            (self.btn_fit, tr("Fit to Window")),
            (self.btn_rot_l, tr("Rotate Left")),
            (self.btn_rot_r, tr("Rotate Right")),
            (self.btn_flip_h, tr("Flip Horizontal")),
            (self.btn_play, tr("Play/Pause Slideshow")),
            (self.btn_exif, tr("EXIF Metadata")),
        ]
        for btn, label in buttons:
            btn.setToolTip(label)
            btn.setAccessibleName(label)

        if not self._is_loaded and not self.filepath:
            return
        if not self._is_loaded:
            if self._error_kind == "special_file":
                self.info_lbl.setText(safe_tr("Skipped special file '%s': not a regular file", self.filepath))
            elif self._error_kind == "too_large":
                self.info_lbl.setText(f"{tr('Could not load image file.')} ({tr('Large File')})")
            else:
                self.info_lbl.setText(tr("Could not load image file."))

        if self._is_loaded and self.view.has_image():
            if hasattr(self, '_movie') and self._movie:
                w, h = self._movie.currentPixmap().width(), self._movie.currentPixmap().height()
            else:
                w, h = self.view._pixmap_item.pixmap().width(), self.view._pixmap_item.pixmap().height()
            self._update_info_label(w, h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Re-center toolbar overlay at the bottom of the view
        tb_w = min(self._toolbar_natural_width(), max(self.view.width() - 20, 0))
        tb_w = max(tb_w, self.toolbar.minimumWidth())
        tb_h = self.toolbar.sizeHint().height()
        x = (self.view.width() - tb_w) // 2
        y = self.view.height() - tb_h - 20
        self.toolbar.setGeometry(x, y, tb_w, tb_h)

    def _toolbar_natural_width(self) -> int:
        """Overlay width with every button shown, even those now in the overflow menu."""
        layout = self.toolbar.layout()
        widths = [w for _item, w in self._toolbar_overflow.item_widths() if w > 0]
        margins = layout.contentsMargins()
        return (margins.left() + margins.right() + sum(widths)
                + max(layout.spacing(), 0) * max(len(widths) - 1, 0))

    def enterEvent(self, event) -> None:
        if self._is_loaded:
            self.toolbar.show()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.toolbar.hide()
        super().leaveEvent(event)

    def toggle_slideshow(self) -> None:
        icon_color = getattr(self, "_icon_color", "#1C1C1E")
        if self.slideshow_timer.isActive():
            self.slideshow_timer.stop()
            self.btn_play.setIcon(_render_monochrome_toolbar_icon("play", icon_color, 16))
        else:
            self.slideshow_timer.start()
            self.btn_play.setIcon(_render_monochrome_toolbar_icon("pause", icon_color, 16))
            
    def _on_slideshow_timeout(self) -> None:
        self.request_next_file.emit()

    def cleanup(self) -> None:
        super().cleanup()
        self.slideshow_timer.stop()
        icon_color = getattr(self, "_icon_color", "#1C1C1E")
        self.btn_play.setIcon(_render_monochrome_toolbar_icon("play", icon_color, 16))
        if hasattr(self, '_movie') and self._movie:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None
        self.view.clear_image()
        self._is_loaded = False
