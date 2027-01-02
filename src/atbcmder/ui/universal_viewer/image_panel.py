"""ImagePanel — Universal viewer panel for raster, vector SVG, animated, multi-page, and RAW/HEIC images."""
from __future__ import annotations

import gzip
import logging
import math
import os
import stat
import threading
from typing import Any, Callable, Dict, Optional

from PySide6.QtCore import (
    QByteArray,
    QEvent,
    QLineF,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QIcon,
    QImage,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QMovie,
    QPainter,
    QPen,
    QPixmap,
    QResizeEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .file_navigator import ViewerFileNavigator
from .image_compare import ImageComparison, reduced_copies
from .image_decoder import (
    ASYNC_DECODE_THRESHOLD,
    CG_PREFERRED_EXTENSIONS,
    EMBEDDED_DECODER,
    SVG_EXTENSIONS,
    ImageDecodeResult,
    ImageDecodeRunnable,
    can_develop_raw,
    decode_image_page,
    inspect_image_frames,
    quick_raw_preview,
)
from .image_prefetch import DecodeRequest, NeighborImageCache
from .image_inspector_sidebar import ImageInspectorSidebar, PixelColorInfo
from .panel_job import JobContext, PanelJobSlot
from .psd_layers import PsdLayer
from .raw_preview import RAW_EXTENSIONS
from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.image_metadata import extract_image_metadata, has_exif_metadata
from atbcmder.core.theme_metrics import font_px, insets
from atbcmder.core.thumbnail_manager import SUPPORTED_EXTENSIONS
from atbcmder.ui.utils import _is_dark_mode

logger = logging.getLogger(__name__)


IMAGE_EXTENSIONS = frozenset(
    SUPPORTED_EXTENSIONS
    | {
        ".ico", ".icns", ".jfif", ".webp", ".svg", ".svgz", ".bmp", ".gif",
        ".png", ".jpg", ".jpeg", ".tif", ".tiff",
        ".heic", ".heif", ".avif", ".psd", ".psb",
        ".cr2", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2",
    }
)

MIN_ZOOM: float = 0.05   # 5%
MAX_ZOOM: float = 32.0   # 3200%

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
    "inspector": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<line x1="15" x2="15" y1="3" y2="21"/>'
    ),
    "eyedropper": (
        '<path d="m2 22 1-1h3l9-9"/><path d="M3 21v-3l9-9"/>'
        '<path d="m15 6 3.4-3.4a2.1 2.1 0 1 1 3 3L18 9l.4.4a2.1 2.1 0 1 1-3 3l-3.8-3.8a2.1 2.1 0 1 1 3-3l.4.4Z"/>'
    ),
    "compare": '<rect x="3" y="4" width="18" height="16" rx="2"/><line x1="12" x2="12" y1="2" y2="22"/>',
    "print": (
        '<path d="M6 9V3h12v6"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/>'
        '<rect x="6" y="14" width="12" height="7"/>'
    ),
    "prev": '<polyline points="15 18 9 12 15 6"/>',
    "next": '<polyline points="9 18 15 12 9 6"/>',
    "step_back": '<polygon points="19 20 9 12 19 4 19 20"/><line x1="5" x2="5" y1="19" y2="5"/>',
    "step_forward": '<polygon points="5 4 15 12 5 20 5 4"/><line x1="19" x2="19" y1="5" y2="19"/>',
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
    """QGraphicsView supporting clamped zoom, Retina 1:1, pinch gestures, vector SVG, and eyedropper."""

    MIN_ZOOM: float = MIN_ZOOM
    MAX_ZOOM: float = MAX_ZOOM

    zoom_changed = Signal(float)
    pixel_hovered = Signal(object)  # PixelColorInfo | None
    pixel_picked = Signal(object)   # PixelColorInfo
    pointer_moved = Signal()
    full_resolution_needed = Signal()  # the preview is too coarse for the current zoom
    #: From this zoom on, pixels are shown as squares with lines between them.
    PIXEL_GRID_ZOOM: float = 8.0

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
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._svg_item: Optional[QGraphicsSvgItem] = None
        self._svg_renderer: Optional[QSvgRenderer] = None
        self._source_image: Optional[QImage] = None
        # Preview pixels per image pixel while a reduced preview is shown, else None.
        self._preview_ratio: Optional[float] = None
        self._last_pointer_pos: Optional[QPointF] = None

        self._image_stretch: bool = False
        self._image_stretch_only_large: bool = True
        self._image_center: bool = True
        self._image_show_transparency: bool = False

        # Transform & zoom state
        self._fit_mode: bool = True
        self._zoom_factor: float = 1.0
        self._rotation_angle: float = 0.0
        self._flip_h: bool = False
        self._flip_v: bool = False
        self._eyedropper_active: bool = False
        # Zoom the user picked (Fit, 1:1, wheel, pinch, +/-). It is reapplied to every
        # image loaded afterwards, until the viewer closes or the user resets the zoom.
        self._sticky_fit: bool = False
        self._sticky_zoom: Optional[float] = None

        self.apply_viewer_settings()

    @staticmethod
    def _checker_brush() -> QBrush:
        """Create a theme-aware transparency checkerboard pattern."""
        dark = _panel_is_dark()
        c1 = QColor(48, 48, 52) if dark else QColor(240, 240, 240)
        c2 = QColor(36, 36, 40) if dark else QColor(200, 200, 200)
        pm = QPixmap(16, 16)
        pm.fill(c1)
        p = QPainter(pm)
        p.fillRect(0, 0, 8, 8, c2)
        p.fillRect(8, 8, 8, 8, c2)
        p.end()
        return QBrush(pm)

    def refresh_background(self) -> None:
        if self._image_show_transparency:
            self.setBackgroundBrush(self._checker_brush())
        else:
            self.setBackgroundBrush(Qt.GlobalColor.black)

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
        self.refresh_background()

        if self.has_image():
            self.apply_stretch_mode()

    def _apply_transform(self, scale: float) -> float:
        """Apply clamped *scale* while preserving rotation and horizontal/vertical flip."""
        clamped = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(scale)))
        t = QTransform()
        t.rotate(self._rotation_angle)
        t.scale(-clamped if self._flip_h else clamped, -clamped if self._flip_v else clamped)
        self.setTransform(t)
        self._zoom_factor = clamped
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not self.shows_pixel_grid())
        self.zoom_changed.emit(clamped)
        self._check_preview_resolution()
        return clamped

    def _check_preview_resolution(self) -> None:
        """Ask for the full image if the preview has fewer pixels than the screen now shows."""
        if self._preview_ratio is None:
            return
        physical_scale = self._zoom_factor * max(1.0, float(self.devicePixelRatioF()))
        if physical_scale > self._preview_ratio * 1.01:  # 1%: rounding of the preview size
            self.full_resolution_needed.emit()

    def shows_pixel_grid(self) -> bool:
        """True if single pixels are large enough to draw lines around them."""
        return (self._zoom_factor >= self.PIXEL_GRID_ZOOM and self._pixmap_item is not None
                and self._preview_ratio is None)

    def drawForeground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        super().drawForeground(painter, rect)
        if not self.shows_pixel_grid():
            return
        area = QRectF(rect).intersected(self.scene_obj.sceneRect())
        if area.isEmpty():
            return
        left, right = math.floor(area.left()), math.ceil(area.right())
        top, bottom = math.floor(area.top()), math.ceil(area.bottom())
        lines = [QLineF(x, top, x, bottom) for x in range(left, right + 1)]
        lines += [QLineF(left, y, right, y) for y in range(top, bottom + 1)]
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for offset, tone in ((0.0, QColor(0, 0, 0, 60)), (1.0 / self._zoom_factor, QColor(255, 255, 255, 60))):
            pen = QPen(tone)  # a dark and a light line, so that one of them shows on any colour
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawLines([line.translated(offset, offset) for line in lines])
        painter.restore()

    def view_rotation(self) -> QTransform:
        """Rotation and flips the user chose, without the zoom."""
        turned = QTransform()
        turned.rotate(self._rotation_angle)
        turned.scale(-1 if self._flip_h else 1, -1 if self._flip_v else 1)
        return turned

    def vector_renderer(self) -> Optional[QSvgRenderer]:
        return self._svg_renderer

    def is_preview(self) -> bool:
        """Return True while a reduced preview stands in for the full image."""
        return self._preview_ratio is not None

    def fits_large_images(self) -> bool:
        """Return True if the next larger-than-window image will open fitted to the window."""
        if self._sticky_zoom is not None:
            return False
        return self._sticky_fit or self._image_stretch or self._image_stretch_only_large

    def current_zoom(self) -> float:
        """Return the active zoom factor in ``[MIN_ZOOM, MAX_ZOOM]``."""
        return self._zoom_factor

    def is_fit_mode(self) -> bool:
        return self._fit_mode

    def set_eyedropper_mode(self, enabled: bool) -> None:
        self._eyedropper_active = bool(enabled)
        if self._eyedropper_active:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.viewport().unsetCursor()

    def apply_stretch_mode(self) -> None:
        """Apply stretch / fit / 1:1 depending on configuration and image size."""
        if not self.has_image():
            return
        rect = self.scene_obj.sceneRect()
        pw = rect.width()
        ph = rect.height()
        vw = self.viewport().width()
        vh = self.viewport().height()

        if pw > 0 and ph > 0 and self._sticky_zoom is not None:
            self._fit_mode = False
            self._apply_transform(self._sticky_zoom)
            self.centerOn(rect.center() if self._image_center else rect.topLeft())
            return

        if pw <= 0 or ph <= 0 or vw <= 0 or vh <= 0:
            return

        if self._sticky_fit:
            self.fit_to_window()
            return

        if self._image_stretch:
            self.fit_to_window()
        elif self._image_stretch_only_large:
            dpr = max(1.0, float(self.devicePixelRatioF()))
            logical_w = pw / dpr
            logical_h = ph / dpr
            if logical_w > vw or logical_h > vh:
                self.fit_to_window()
            else:
                self.zoom_1_to_1()
        else:
            self.zoom_1_to_1()

    def clear_image(self) -> None:
        """Release scene-owned pixels/vector items and reset view transform state."""
        self._pixmap_item = None
        self._svg_item = None
        self._svg_renderer = None
        self._source_image = None
        self._preview_ratio = None
        self._rotation_angle = 0.0
        self._flip_h = False
        self._flip_v = False
        self._zoom_factor = 1.0
        self._fit_mode = True
        self.resetTransform()
        self.scene_obj.clear()
        self.scene_obj.setSceneRect(QRectF())

    def set_pixmap(
        self,
        pixmap: QPixmap,
        *,
        source_image: Optional[QImage] = None,
        preserve_view: bool = False,
        full_size: Optional[QSize] = None,
    ) -> None:
        """Display a raster *pixmap* in the scene.

        If *pixmap* is a reduced preview, *full_size* is the size of the whole image. The
        scene always uses full-image coordinates, so zoom, rotation and size are unaffected.
        """
        saved = (self._zoom_factor, self._rotation_angle, self._flip_h, self._flip_v, self._fit_mode)
        self._pixmap_item = None
        self._svg_item = None
        self._svg_renderer = None
        self.scene_obj.clear()
        self._pixmap_item = self.scene_obj.addPixmap(pixmap)
        self._source_image = source_image if (source_image is not None and not source_image.isNull()) else pixmap.toImage()
        if full_size is not None and not pixmap.isNull():
            self._pixmap_item.setTransform(QTransform.fromScale(
                full_size.width() / pixmap.width(), full_size.height() / pixmap.height(),
            ))
            self._preview_ratio = pixmap.width() / full_size.width()
            self.scene_obj.setSceneRect(QRectF(0, 0, full_size.width(), full_size.height()))
        else:
            self._preview_ratio = None
            self.scene_obj.setSceneRect(QRectF(pixmap.rect()))

        if preserve_view:
            self._zoom_factor, self._rotation_angle, self._flip_h, self._flip_v, self._fit_mode = saved
            if self._fit_mode:
                self.fit_to_window()
            else:
                self._apply_transform(self._zoom_factor)
        else:
            self._rotation_angle = 0.0
            self._flip_h = False
            self._flip_v = False
            self.apply_stretch_mode()

    def replace_preview(self, image: QImage) -> None:
        """Swap the preview for the full *image*, keeping zoom, position, rotation and flip."""
        if self._pixmap_item is None or self._preview_ratio is None:
            return
        self._preview_ratio = None
        self._pixmap_item.setPixmap(QPixmap.fromImage(image))
        self._pixmap_item.setTransform(QTransform())
        self._source_image = image
        self._apply_transform(self._zoom_factor)

    def update_animation_pixmap(self, pixmap: QPixmap) -> None:
        """Swap the current frame pixmap of an animated image without disturbing zoom/rotation."""
        if self._pixmap_item is None:
            self.set_pixmap(pixmap)
            return
        self._pixmap_item.setPixmap(pixmap)
        self._source_image = pixmap.toImage()

    def set_svg(self, filepath: str) -> bool:
        """Load a vector ``.svg`` / ``.svgz`` using ``QGraphicsSvgItem`` for crisp 3200% zoom."""
        try:
            ext = os.path.splitext(filepath)[1].lower()
            if ext == ".svgz":
                with gzip.open(filepath, "rb") as fh:
                    raw = fh.read()
                renderer = QSvgRenderer(QByteArray(raw))
            else:
                renderer = QSvgRenderer(filepath)
            if not renderer.isValid():
                return False

            default_size = renderer.defaultSize()
            if default_size.isEmpty() or default_size.width() <= 0 or default_size.height() <= 0:
                return False

            svg_item = QGraphicsSvgItem()
            svg_item.setSharedRenderer(renderer)
            bounds = svg_item.boundingRect()
            if bounds.isEmpty():
                bounds = QRectF(0.0, 0.0, float(default_size.width()), float(default_size.height()))

            self.clear_image()
            self._svg_renderer = renderer
            self._svg_item = svg_item
            self.scene_obj.addItem(svg_item)
            self.scene_obj.setSceneRect(bounds)

            # Rasterize a bounded copy for RGB histogram and eyedropper sampling.
            sample_w = max(1, min(1024, int(round(bounds.width()))))
            sample_h = max(1, min(1024, int(round(bounds.height()))))
            sample_img = QImage(sample_w, sample_h, QImage.Format.Format_ARGB32_Premultiplied)
            sample_img.fill(Qt.GlobalColor.transparent)
            p = QPainter(sample_img)
            renderer.render(p, QRectF(0, 0, sample_w, sample_h))
            p.end()
            self._source_image = sample_img

            self.apply_stretch_mode()
            return True
        except Exception as exc:
            logger.debug("Vector SVG load failed for %s: %s", filepath, exc)
            return False

    def image_size(self) -> QSize:
        """Return logical pixel dimensions of the displayed raster or vector item."""
        if self._pixmap_item is not None:
            if self._preview_ratio is not None:
                return self.scene_obj.sceneRect().size().toSize()
            return self._pixmap_item.pixmap().size()
        if self._svg_item is not None:
            br = self._svg_item.boundingRect()
            return QSize(max(1, int(round(br.width()))), max(1, int(round(br.height()))))
        return QSize(0, 0)

    def source_image(self) -> Optional[QImage]:
        return self._source_image

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # Only re-fit on resize when in fit-to-window mode; preserve manual zoom & rotation!
        if self._fit_mode and self.has_image():
            self.fit_to_window()

    def has_image(self) -> bool:
        return self._pixmap_item is not None or self._svg_item is not None

    def _zoom_by_factor(self, factor: float, anchor_pos: Optional[QPointF] = None) -> float:
        if not self.has_image():
            return self._zoom_factor
        old_scene_pos = self.mapToScene(anchor_pos.toPoint()) if anchor_pos is not None else None
        self._fit_mode = False
        new_zoom = self._apply_transform(self._zoom_factor * factor)
        if anchor_pos is not None and old_scene_pos is not None:
            new_scene_pos = self.mapToScene(anchor_pos.toPoint())
            delta = new_scene_pos - old_scene_pos
            self.translate(delta.x(), delta.y())
        self._remember_zoom()
        return new_zoom

    def set_zoom(self, zoom: float) -> float:
        if not self.has_image():
            return self._zoom_factor
        self._fit_mode = False
        new_zoom = self._apply_transform(zoom)
        self._remember_zoom()
        return new_zoom

    def _remember_zoom(self) -> None:
        self._sticky_fit = False
        self._sticky_zoom = self._zoom_factor

    def user_fit_to_window(self) -> None:
        """Fit the current image and keep fitting the images loaded after it."""
        if not self.has_image():
            return
        self.fit_to_window()
        self._sticky_fit = True
        self._sticky_zoom = None

    def user_zoom_1_to_1(self) -> None:
        """Show the current image at 1:1 and keep that scale for the images loaded after it."""
        if not self.has_image():
            return
        self.zoom_1_to_1()
        self._remember_zoom()

    def zoom_choice(self) -> tuple[bool, Optional[float]]:
        """Return the user's zoom choice as ``(fit, zoom)``; ``(False, None)`` means none."""
        return self._sticky_fit, self._sticky_zoom

    def restore_zoom_choice(self, choice: tuple[bool, Optional[float]]) -> None:
        """Adopt a choice from :meth:`zoom_choice`; it applies from the next loaded image."""
        fit, zoom = choice
        self._sticky_fit = bool(fit)
        self._sticky_zoom = None if fit or zoom is None else max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(zoom)))

    def forget_zoom_choice(self) -> None:
        """Drop the user's zoom choice so new images use the configured default again."""
        self._sticky_fit = False
        self._sticky_zoom = None

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self.has_image():
            return
        delta_y = event.angleDelta().y()
        if delta_y == 0:
            return
        zoom_in_factor = 1.15
        factor = zoom_in_factor if delta_y > 0 else (1.0 / zoom_in_factor)
        self._zoom_by_factor(factor, event.position())
        event.accept()

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            # Moved to a denser screen: the window may keep its size, so no resize follows.
            self._check_preview_resolution()
        if event.type() == QEvent.Type.NativeGesture and self.has_image():
            gesture_type = getattr(event, "gestureType", None)
            if callable(gesture_type) and gesture_type() == Qt.NativeGestureType.ZoomNativeGesture:
                value = float(event.value())  # type: ignore[attr-defined]
                factor = max(0.5, min(2.0, 1.0 + value))
                pos = event.position() if hasattr(event, "position") else None  # type: ignore[attr-defined]
                self._zoom_by_factor(factor, pos)
                event.accept()
                return True
        return super().viewportEvent(event)

    def _sample_pixel_at(self, viewport_pos: QPointF) -> Optional[PixelColorInfo]:
        if not self.has_image() or self._source_image is None or self._source_image.isNull():
            return None
        if self._preview_ratio is not None:
            return None  # Preview pixels are averages; report colours only from the real image.
        scene_pt = self.mapToScene(viewport_pos.toPoint())
        rect = self.scene_obj.sceneRect()
        if not rect.contains(scene_pt) or rect.width() <= 0 or rect.height() <= 0:
            return None
        # Map scene coordinates to _source_image pixel coordinates (handles SVG sample scaling too)
        rel_x = (scene_pt.x() - rect.left()) / rect.width()
        rel_y = (scene_pt.y() - rect.top()) / rect.height()
        img = self._source_image
        ix = max(0, min(img.width() - 1, int(rel_x * img.width())))
        iy = max(0, min(img.height() - 1, int(rel_y * img.height())))
        color = img.pixelColor(ix, iy)
        return PixelColorInfo(
            x=int(scene_pt.x()),
            y=int(scene_pt.y()),
            r=color.red(),
            g=color.green(),
            b=color.blue(),
            a=color.alpha(),
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._last_pointer_pos is None or pos != self._last_pointer_pos:
            self._last_pointer_pos = QPointF(pos)
            self.pointer_moved.emit()
        if self.has_image():
            info = self._sample_pixel_at(pos)
            self.pixel_hovered.emit(info)
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            plain = not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
            if plain:
                event.ignore()
                return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._eyedropper_active and event.button() == Qt.MouseButton.LeftButton and self.has_image():
            info = self._sample_pixel_at(event.position())
            if info is not None:
                cb = QGuiApplication.clipboard()
                if cb is not None:
                    cb.setText(info.hex_rgb)
                self.pixel_hovered.emit(info)
                self.pixel_picked.emit(info)
            event.accept()
            return
        super().mousePressEvent(event)

    def fit_to_window(self) -> None:
        if not self.has_image():
            return
        rect = self.scene_obj.sceneRect()
        vw = float(max(1, self.viewport().width()))
        vh = float(max(1, self.viewport().height()))
        rot = int(round(self._rotation_angle)) % 180
        rw, rh = (rect.height(), rect.width()) if rot == 90 else (rect.width(), rect.height())
        if rw <= 0 or rh <= 0:
            return
        scale = min(vw / rw, vh / rh)
        self._fit_mode = True
        self._apply_transform(scale)
        self.centerOn(rect.center())

    def zoom_1_to_1(self) -> None:
        """Render at exact 1:1 physical pixel scale accounting for macOS Retina DPR."""
        if not self.has_image():
            return
        dpr = max(1.0, float(self.devicePixelRatioF()))
        self._fit_mode = False
        self._apply_transform(1.0 / dpr)

    def zoom_in(self) -> None:
        self._zoom_by_factor(1.15)

    def zoom_out(self) -> None:
        self._zoom_by_factor(1.0 / 1.15)

    def rotate_image(self, angle: float) -> None:
        if not self.has_image():
            return
        self._rotation_angle = (self._rotation_angle + angle) % 360.0
        if self._fit_mode:
            self.fit_to_window()
        else:
            self._apply_transform(self._zoom_factor)

    def flip_image(self, horizontal: bool, vertical: bool) -> None:
        if not self.has_image():
            return
        if horizontal:
            self._flip_h = not self._flip_h
        if vertical:
            self._flip_v = not self._flip_v
        self._apply_transform(self._zoom_factor)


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
    """Panel for viewing raster, vector SVG, animated GIF/WebP, multi-page TIFF/ICO, and RAW/HEIC images."""

    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.IMAGE]
    ASYNC_DECODE_THRESHOLD: int = ASYNC_DECODE_THRESHOLD
    SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS

    CAPABILITIES = (
        ViewerCapabilities.ZOOM
        | ViewerCapabilities.EDIT_HANDOFF
        | ViewerCapabilities.FULLSCREEN_AUTO_HIDE
    )
    REUSABLE = True

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self.metadata: Dict[str, Any] = {}
        self._error_kind: str = ""
        self._movie: Optional[QMovie] = None
        self._movie_paused: bool = False

        # Multi-page state (TIFF / ICO / ICNS)
        self._page_index: int = 0
        self._page_count: int = 1
        self._decoder_used: str = ""

        # Async decode cancellation / generation guard
        self._decode_generation: int = 0
        self._decode_cancel: Optional[threading.Event] = None
        self._is_decoding_async: bool = False
        self._full_requested: bool = False  # full decode started for the current preview
        # Identity of the file being shown, to keep its first page for going back.
        self._load_request: Optional[DecodeRequest] = None
        self._load_stamp: tuple[int, int] = (0, 0)
        self._neighbors = NeighborImageCache(
            self, byte_budget=self._prefetch_budget(), max_file_size=self.MAX_RENDER_SIZE)

        # Transient feedback (e.g. "Copied #RRGGBB")
        self._status_flash: str = ""
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._clear_status_flash)

        # Fullscreen chrome auto-hide & refit timers
        self._installed_window: Optional[QWidget] = None
        self._in_fullscreen: bool = False
        self._fullscreen_idle_timer = QTimer(self)
        self._fullscreen_idle_timer.setSingleShot(True)
        self._fullscreen_idle_timer.setInterval(2500)
        self._fullscreen_idle_timer.timeout.connect(self._on_fullscreen_idle)

        self._refit_timer = QTimer(self)
        self._refit_timer.setSingleShot(True)
        self._refit_timer.setInterval(0)
        self._refit_timer.timeout.connect(self._refit_for_viewport)

        self.slideshow_timer = QTimer(self)
        self.slideshow_timer.setInterval(3000)  # 3 seconds default
        self.slideshow_timer.timeout.connect(self._on_slideshow_timeout)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Center area: InteractiveImageView + dockable right Inspector sidebar
        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(0)

        self.view = InteractiveImageView(self)
        self.view.zoom_changed.connect(self._on_zoom_changed)
        self.view.pixel_hovered.connect(self._on_pixel_hovered)
        self.view.pixel_picked.connect(self._on_pixel_picked)
        self.view.pointer_moved.connect(self.on_user_active)
        self.view.full_resolution_needed.connect(self._load_full_resolution)
        content_row.addWidget(self.view, 1)
        self.comparison: Optional[ImageComparison] = None  # created when it is first needed
        self._content_row = content_row
        #: Returns the files to choose a second picture from; by default those in the folder.
        self.compare_candidates: Optional[Callable[[], list[str]]] = None
        self._compare_jobs = [PanelJobSlot(self), PanelJobSlot(self)]
        self._raw_developed = False
        self._quick_shown = False  # a small picture stands in until the worker is done

        self.inspector = ImageInspectorSidebar(self)
        self.inspector.eyedropper_toggled.connect(self.set_eyedropper_mode)
        self.inspector.close_requested.connect(lambda: self.set_inspector_visible(False))
        self.inspector.hide()
        content_row.addWidget(self.inspector)

        layout.addLayout(content_row, 1)

        # Toolbar overlay
        self.toolbar = QWidget(self.view)
        self.toolbar.setObjectName("ImageToolbar")
        self.toolbar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        t_layout = QHBoxLayout(self.toolbar)
        t_layout.setContentsMargins(*insets("md", "xs"))

        # Toolbar actions (monochrome vector icons + accessible names)
        self.btn_zoom_out = QPushButton("", self.toolbar)
        self.btn_zoom_out.clicked.connect(self.view.zoom_out)

        self.btn_zoom_in = QPushButton("", self.toolbar)
        self.btn_zoom_in.clicked.connect(self.view.zoom_in)

        self.btn_1to1 = QPushButton("1:1", self.toolbar)
        self.btn_1to1.clicked.connect(self.view.user_zoom_1_to_1)

        self.btn_fit = QPushButton("", self.toolbar)
        self.btn_fit.clicked.connect(self.view.user_fit_to_window)

        self.btn_rot_l = QPushButton("", self.toolbar)
        self.btn_rot_l.clicked.connect(lambda: self.view.rotate_image(-90))

        self.btn_rot_r = QPushButton("", self.toolbar)
        self.btn_rot_r.clicked.connect(lambda: self.view.rotate_image(90))

        self.btn_flip_h = QPushButton("", self.toolbar)
        self.btn_flip_h.clicked.connect(lambda: self.view.flip_image(True, False))

        self.btn_play = QPushButton("", self.toolbar)
        self.btn_play.clicked.connect(self.toggle_slideshow)

        # Multi-page navigator controls (shown for multi-page TIFF / ICO / ICNS)
        self.btn_prev_page = QPushButton("", self.toolbar)
        self.btn_prev_page.clicked.connect(self.prev_page)
        self.lbl_page = QLabel("", self.toolbar)
        self.btn_next_page = QPushButton("", self.toolbar)
        self.btn_next_page.clicked.connect(self.next_page)

        # Animation playback & frame-step controls (shown for multi-frame GIF / WebP)
        self.btn_anim_prev = QPushButton("", self.toolbar)
        self.btn_anim_prev.clicked.connect(lambda: self.step_animation_frame(-1))
        self.btn_anim_play = QPushButton("", self.toolbar)
        self.btn_anim_play.clicked.connect(self.toggle_animation_play)
        self.btn_anim_next = QPushButton("", self.toolbar)
        self.btn_anim_next.clicked.connect(lambda: self.step_animation_frame(1))
        self.lbl_anim_frame = QLabel("", self.toolbar)

        self.btn_eyedropper = QPushButton("", self.toolbar)
        self.btn_eyedropper.setCheckable(True)
        self.btn_eyedropper.toggled.connect(self.set_eyedropper_mode)

        self.btn_raw = QPushButton("RAW", self.toolbar)  # shown for RAW files that can be developed
        self.btn_raw.setCheckable(True)
        self.btn_raw.clicked.connect(self._develop_raw)
        self.btn_raw.hide()

        self.btn_compare = QPushButton("", self.toolbar)
        self.btn_compare.clicked.connect(lambda: self.start_comparison())
        self.btn_print = QPushButton("", self.toolbar)
        self.btn_print.clicked.connect(self.print_image)

        self.btn_inspector = QPushButton("", self.toolbar)
        self.btn_inspector.setCheckable(True)
        self.btn_inspector.toggled.connect(self.set_inspector_visible)

        self.btn_layers = QPushButton("", self.toolbar)
        self.btn_layers.clicked.connect(self.show_layers)
        self.btn_layers.hide()
        self._layers: list[PsdLayer] = []
        self._missing_package = ""

        self.btn_exif = QPushButton("", self.toolbar)
        self.btn_exif.clicked.connect(self.show_exif)

        toolbar_widgets = [
            self.btn_zoom_out, self.btn_zoom_in, self.btn_1to1, self.btn_fit,
            self.btn_rot_l, self.btn_rot_r, self.btn_flip_h, self.btn_play,
            self.btn_prev_page, self.lbl_page, self.btn_next_page,
            self.btn_anim_prev, self.btn_anim_play, self.btn_anim_next, self.lbl_anim_frame,
            self.btn_raw, self.btn_eyedropper, self.btn_compare, self.btn_print,
            self.btn_inspector, self.btn_layers, self.btn_exif,
        ]
        for w in toolbar_widgets:
            if isinstance(w, QPushButton):
                w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                if not w.text():
                    w.setIconSize(QSize(16, 16))
            t_layout.addWidget(w)

        self._set_multipage_controls_visible(False)
        self._set_animation_controls_visible(False)

        self._toolbar_overflow = OverflowController(self.toolbar)
        self.toolbar.hide()  # Initial hide

        # Info bar at bottom
        self.info_lbl = QLabel(self)
        self.info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.info_lbl)

        self.retranslate_ui()
        self._apply_theme()
        self.bind_theme(self._on_theme_changed)
        self._install_window_filter()

    @property
    def is_loading(self) -> bool:
        return self._is_decoding_async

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
                    f"QWidget#ImageToolbar QLabel {{ color: #F5F5F7; font-size: {font_px('caption')}px; padding: 0 4px; }}"
                )
                btn_style = (
                    "QPushButton { color: #F5F5F7; background: transparent; border: none; "
                    f"font-size: {font_px('body')}px; font-weight: 600; padding: 4px 6px; border-radius: 4px; }} "
                    "QPushButton:hover { background-color: rgba(255, 255, 255, 0.16); } "
                    "QPushButton:checked { background-color: rgba(10, 132, 255, 0.55); }"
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
                    f"QWidget#ImageToolbar QLabel {{ color: #1C1C1E; font-size: {font_px('caption')}px; padding: 0 4px; }}"
                )
                btn_style = (
                    "QPushButton { color: #1C1C1E; background: transparent; border: none; "
                    f"font-size: {font_px('body')}px; font-weight: 600; padding: 4px 6px; border-radius: 4px; }} "
                    "QPushButton:hover { background-color: rgba(0, 0, 0, 0.08); } "
                    "QPushButton:checked { background-color: rgba(10, 132, 255, 0.25); }"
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
            anim_key = "play" if self._movie_paused else "pause"
            icon_map = [
                (self.btn_zoom_out, "zoom_out"),
                (self.btn_zoom_in, "zoom_in"),
                (self.btn_fit, "fit"),
                (self.btn_rot_l, "rotate_left"),
                (self.btn_rot_r, "rotate_right"),
                (self.btn_flip_h, "flip_h"),
                (self.btn_play, play_key),
                (self.btn_prev_page, "prev"),
                (self.btn_next_page, "next"),
                (self.btn_anim_prev, "step_back"),
                (self.btn_anim_play, anim_key),
                (self.btn_anim_next, "step_forward"),
                (self.btn_eyedropper, "eyedropper"),
                (self.btn_compare, "compare"),
                (self.btn_print, "print"),
                (self.btn_inspector, "inspector"),
                (self.btn_exif, "info"),
            ]
            for labelled in (self.btn_1to1, self.btn_raw, self.btn_layers):
                if labelled.styleSheet() != btn_style:
                    labelled.setStyleSheet(btn_style)
            for btn, icon_name in icon_map:
                if btn.styleSheet() != btn_style:
                    btn.setStyleSheet(btn_style)
                btn.setIcon(_render_monochrome_toolbar_icon(icon_name, icon_color, 16))
                btn.setIconSize(QSize(16, 16))

            self.view.refresh_background()
            self.inspector.apply_theme()
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Apply viewer settings to image view."""
        self.view.apply_viewer_settings(cfg)

    @staticmethod
    def _prefetch_budget() -> int:
        """Bytes of decoded neighbour images to keep."""
        from ...core.config import Config
        try:
            megabytes = int(Config().get("viewer", "image_prefetch_mb", default=128))
        except (TypeError, ValueError):
            megabytes = 128
        return max(0, megabytes) * 1024 * 1024

    def _decode_request(self, filepath: str) -> DecodeRequest:
        """The decode a plain load of *filepath* asks for."""
        from ...core.config import Config
        return DecodeRequest(
            filepath, bool(Config().get("viewer", "image_exif_rotate", default=True)), self._preview_bounds())

    def prefetch_neighbor(self, filepath: str) -> None:
        if os.path.splitext(filepath)[1].lower() in IMAGE_EXTENSIONS:
            self._neighbors.prefetch(self._decode_request(filepath))

    def release_caches(self) -> None:
        self._neighbors.clear()

    def prepare_reuse(self) -> None:
        super().prepare_reuse()
        self.bind_theme(self._on_theme_changed)

    def _cancel_pending_decode(self) -> None:
        self._decode_generation += 1
        if self._decode_cancel is not None:
            self._decode_cancel.set()
            self._decode_cancel = None
        self._is_decoding_async = False
        self._full_requested = False

    def _stop_movie(self) -> None:
        if self._movie is not None:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None
        self._movie_paused = False
        self._set_animation_controls_visible(False)

    def _set_multipage_controls_visible(self, visible: bool) -> None:
        self.btn_prev_page.setVisible(visible)
        self.lbl_page.setVisible(visible)
        self.btn_next_page.setVisible(visible)

    def _set_animation_controls_visible(self, visible: bool) -> None:
        self.btn_anim_prev.setVisible(visible)
        self.btn_anim_play.setVisible(visible)
        self.btn_anim_next.setVisible(visible)
        self.lbl_anim_frame.setVisible(visible)

    def _update_page_controls(self) -> None:
        show_pages = self._page_count > 1 and self._movie is None
        self._set_multipage_controls_visible(show_pages)
        if show_pages:
            self.lbl_page.setText(safe_tr("Page %d / %d", self._page_index + 1, self._page_count))
            self.btn_prev_page.setEnabled(self._page_index > 0)
            self.btn_next_page.setEnabled(self._page_index < self._page_count - 1)
        self._reposition_toolbar()

    def _update_animation_controls(self) -> None:
        if self._movie is None:
            self._set_animation_controls_visible(False)
            return
        self._set_animation_controls_visible(True)
        total = max(1, self._movie.frameCount())
        curr = max(0, self._movie.currentFrameNumber()) + 1
        self.lbl_anim_frame.setText(safe_tr("Frame %d / %d", curr, total))
        icon_color = getattr(self, "_icon_color", "#1C1C1E")
        self.btn_anim_play.setIcon(_render_monochrome_toolbar_icon("play" if self._movie_paused else "pause", icon_color, 16))
        self._reposition_toolbar()

    def load(self, filepath: str) -> None:
        self._cancel_pending_decode()
        self._neighbors.cancel()
        self._load_request = None
        self._stop_movie()
        self.stop_comparison()
        self._raw_developed = False
        self._quick_shown = False
        self.btn_raw.setChecked(False)
        self.btn_raw.hide()
        self.btn_layers.hide()
        self._layers = []
        self._missing_package = ""

        self.filepath = filepath
        self.metadata.clear()
        self._error_kind = ""
        self._page_index = 0
        self._page_count = 1
        self._decoder_used = ""
        self._status_flash = ""

        self.view.clear_image()
        self.inspector.clear()
        self._set_multipage_controls_visible(False)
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

        ext = os.path.splitext(filepath)[1].lower()

        # 1. Vector SVG / SVGZ via QGraphicsSvgItem (crisp up to 3200% zoom)
        if ext in SVG_EXTENSIONS:
            if self.view.set_svg(filepath):
                self._is_loaded = True
                self._decoder_used = "svg"
                sz = self.view.image_size()
                self.metadata = extract_image_metadata(filepath, width=sz.width(), height=sz.height())
                self.metadata.setdefault("Format", "SVG")
                self.inspector.set_image_data(
                    self.view.source_image(), self.metadata, filepath, width=sz.width(), height=sz.height()
                )
                self._update_info_label(sz.width(), sz.height())
                return
            # Safe fallback to raster decode if QGraphicsSvgItem fails

        self._load_request = self._decode_request(filepath)
        self._load_stamp = (st.st_mtime_ns, st.st_size)
        cached = self._neighbors.get(self._load_request)
        if cached is not None:
            self._apply_decode_result(cached)
            return

        if ext in RAW_EXTENSIONS and self._show_quick_raw(filepath):
            self._load_static_page(0, file_size=st.st_size)
            return

        # 2. Multi-frame animations (only trigger QMovie when frame/image count > 1)
        is_animated, frame_count = inspect_image_frames(filepath)
        if is_animated:
            movie = QMovie(filepath)
            if not movie.isValid() or (movie.frameCount() == 1):
                movie.deleteLater()
            else:
                self._movie = movie
                self._movie_paused = False
                self._movie.frameChanged.connect(self._on_movie_frame)
                self._is_loaded = True
                self._decoder_used = "movie"
                self._movie.start()
                self._extract_metadata()
                self._update_animation_controls()
                return

        self._page_count = max(1, frame_count)
        self._load_static_page(0, file_size=st.st_size)

    def _show_quick_raw(self, filepath: str) -> bool:
        """Show a small picture from a RAW file at once; a better one follows from a worker."""
        request = self._load_request
        quick = quick_raw_preview(filepath, exif_rotate=request.exif_rotate if request else True)
        if quick is None or quick.image is None:
            return False
        self.view.set_pixmap(
            QPixmap.fromImage(quick.image), source_image=quick.image, full_size=quick.full_size)
        self._is_loaded = True
        self._decoder_used = quick.decoder
        self._quick_shown = True
        self._page_count = 1
        return True

    def _develop_raw(self, develop: bool) -> None:
        """Switch between the camera's own picture and the decoded RAW data."""
        self._cancel_pending_decode()
        self._raw_developed = develop
        self._quick_shown = True
        self._load_static_page(0)

    def _preview_bounds(self) -> Optional[QSize]:
        """Return the screen size in physical pixels if a preview will do, else None."""
        if self._page_count > 1 or not self.view.fits_large_images():
            return None
        if not self.inspector.isHidden() or self.view._eyedropper_active:
            return None
        screen = self.screen()
        return screen.size() * max(1.0, float(self.view.devicePixelRatioF())) if screen is not None else None

    def _load_static_page(self, page_index: int, *, file_size: Optional[int] = None) -> None:
        from ...core.config import Config
        cfg = Config()
        exif_rotate = bool(cfg.get("viewer", "image_exif_rotate", default=True))

        ext = os.path.splitext(self.filepath)[1].lower()
        if file_size is None:
            try:
                file_size = os.path.getsize(self.filepath)
            except OSError:
                file_size = 0

        use_async = (
            file_size > self.ASYNC_DECODE_THRESHOLD
            or ext in CG_PREFERRED_EXTENSIONS
            or self.ASYNC_DECODE_THRESHOLD <= 0
        )

        if not use_async:
            result = decode_image_page(
                self.filepath, page_index, exif_rotate=exif_rotate, preview_bounds=self._preview_bounds(),
            )
            self._apply_decode_result(result)
            return

        self._cancel_pending_decode()
        gen = self._decode_generation
        cancel_ev = threading.Event()
        self._decode_cancel = cancel_ev
        self._is_decoding_async = True
        self._full_requested = self.view.has_image()  # do not start another one for a coarse picture
        self.info_lbl.setText(tr("Loading image..."))

        task = ImageDecodeRunnable(
            self.filepath,
            gen,
            cancel_ev,
            page_index=page_index,
            exif_rotate=exif_rotate,
            preview_bounds=self._preview_bounds(),
            develop_raw=self._raw_developed,
        )
        task.signals.finished.connect(self._on_async_decode_finished)
        QThreadPool.globalInstance().start(task)

    def _load_full_resolution(self) -> None:
        """Decode the whole image in the background; the preview stays visible until then."""
        if self._full_requested or not self.view.is_preview():
            return
        from ...core.config import Config

        self._cancel_pending_decode()
        self._full_requested = True
        self._decode_cancel = threading.Event()
        task = ImageDecodeRunnable(
            self.filepath,
            self._decode_generation,
            self._decode_cancel,
            page_index=self._page_index,
            exif_rotate=bool(Config().get("viewer", "image_exif_rotate", default=True)),
            develop_raw=self._raw_developed,
        )
        task.signals.finished.connect(self._on_full_resolution_ready)
        QThreadPool.globalInstance().start(task)

    def _on_full_resolution_ready(self, generation: int, result: object) -> None:
        if generation != self._decode_generation or not isinstance(result, ImageDecodeResult):
            return
        self._decode_cancel = None
        image = result.image
        if image is None or image.isNull() or image.size() != self.view.image_size():
            logger.debug("Keeping the preview of %s: full decode unusable (%s)", self.filepath, result.error)
            self._full_requested = False  # the next zoom step tries again
            return
        self._decoder_used = result.decoder
        self.view.replace_preview(image)
        self._show_in_inspector(image)

    def _on_async_decode_finished(self, generation: int, result: object) -> None:
        if generation != self._decode_generation or not isinstance(result, ImageDecodeResult):
            return
        self._is_decoding_async = False
        self._full_requested = False
        self._decode_cancel = None
        if result.filepath != self.filepath or result.error == "cancelled":
            return
        self._apply_decode_result(result)

    def _apply_decode_result(self, result: ImageDecodeResult) -> None:
        if result.image is None or result.image.isNull():
            self._error_kind = "load_failed"
            self._is_loaded = False
            self.view.clear_image()
            self.inspector.clear()
            self._set_multipage_controls_visible(False)
            self._missing_package = result.missing_package
            self.info_lbl.setText(self._load_failure_text())
            return

        self._page_index = result.page_index
        self._page_count = max(1, result.page_count)
        self._raw_developed = self._raw_developed and not result.is_embedded
        self._decoder_used = result.decoder
        self.metadata = dict(result.metadata)

        if result.page_index == 0 and self._load_request is not None and not self._raw_developed:
            self._neighbors.put(self._load_request, result, self._load_stamp)

        pixmap = QPixmap.fromImage(result.image)
        # A RAW file already shows a smaller version, which the user may have zoomed or turned.
        self.view.set_pixmap(
            pixmap, source_image=result.image, full_size=result.full_size, preserve_view=self._quick_shown)
        self._quick_shown = False
        self._is_loaded = True
        is_raw = os.path.splitext(self.filepath)[1].lower() in RAW_EXTENSIONS
        self.btn_raw.setVisible(is_raw and (self._raw_developed or result.is_embedded and can_develop_raw()))
        self.btn_raw.setChecked(self._raw_developed)
        self._layers = result.layers
        self.btn_layers.setVisible(bool(self._layers))

        self._show_in_inspector(result.image)
        self._update_page_controls()
        self._refresh_info_label()
        if self._preview_bounds() is None:
            # The inspector or eyedropper was opened while this preview was decoding.
            self._load_full_resolution()

    # ------------------------------------------------------------------
    # Comparison with a second picture, printing
    # ------------------------------------------------------------------

    def _other_picture(self) -> str:
        """The next picture after this one, or the one before it."""
        if self.compare_candidates is not None:
            files = self.compare_candidates()
        else:
            files = ViewerFileNavigator(self.filepath).file_list
        here = files.index(self.filepath) if self.filepath in files else -1
        others = files[here + 1:] + files[:max(here, 0)][::-1]
        return next((path for path in others if os.path.splitext(path)[1].lower() in IMAGE_EXTENSIONS), "")

    def start_comparison(self, other: str = "") -> bool:
        """Show this picture and *other* together; without *other*, take the next one or ask."""
        if not self._is_loaded:
            return False
        other = other or self._other_picture()
        if not other and not (other := self._ask_for_picture()):
            return False
        if self.comparison is None:
            self.comparison = ImageComparison(self)
            self.comparison.close_requested.connect(self.stop_comparison)
            self.comparison.choose_requested.connect(self._choose_other_picture)
            self._content_row.insertWidget(1, self.comparison, 1)
        if self._movie is not None:
            self._movie.setPaused(True)
            self._movie_paused = True
        self.toolbar.hide()
        self.view.hide()
        self.comparison.show()
        self._load_for_comparison(0, self.filepath)
        self._load_for_comparison(1, other)
        return True

    def _ask_for_picture(self) -> str:
        patterns = " ".join(f"*{ext}" for ext in sorted(IMAGE_EXTENSIONS))
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Compare"), os.path.dirname(self.filepath), f"{tr('Images')} ({patterns})")
        return path

    def _choose_other_picture(self) -> None:
        if path := self._ask_for_picture():
            self._load_for_comparison(1, path)

    def _load_for_comparison(self, side: int, filepath: str) -> None:
        comparison = self.comparison
        if comparison is None:
            return
        comparison.set_message(side, filepath, tr("Loading image..."))
        rotate = self._decode_request(filepath).exif_rotate
        limit = self.MAX_RENDER_SIZE

        def decode(context: JobContext) -> list[QImage]:
            if os.path.getsize(filepath) > limit:
                raise ValueError("too large")
            result = decode_image_page(filepath, exif_rotate=rotate, cancel_check=context.cancelled)
            context.check()
            if result.image is None:
                raise ValueError(result.error)
            return reduced_copies(result.image)

        self._compare_jobs[side].start(
            decode,
            on_done=lambda levels: comparison.set_picture(side, filepath, levels),
            on_error=lambda _error: comparison.set_message(side, filepath, tr("Could not load image file.")))

    @property
    def is_comparing(self) -> bool:
        return self.comparison is not None and not self.comparison.isHidden()

    def stop_comparison(self) -> None:
        for job in self._compare_jobs:
            job.cancel()
        if self.comparison is not None and self.is_comparing:
            self.comparison.hide()
            self.comparison.clear()
            self.view.show()

    def print_image(self) -> None:
        """Print the picture as it is shown, with all its pixels."""
        image = self.view.source_image()
        if not self._is_loaded or image is None:
            return
        from .image_print import print_picture  # the print module is rarely needed

        if self.view.is_preview():
            QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                full = decode_image_page(
                    self.filepath, self._page_index, exif_rotate=self._decode_request(self.filepath).exif_rotate,
                    develop_raw=self._raw_developed)
            finally:
                QGuiApplication.restoreOverrideCursor()
            image = full.image or image
        printed = print_picture(
            self, os.path.basename(self.filepath), image, self.view.vector_renderer(), self.view.view_rotation())
        if printed is False:
            self._flash(tr("Failed"))

    def _flash(self, message: str) -> None:
        self._status_flash = message
        self._flash_timer.start(2000)
        self._refresh_info_label()

    def _show_in_inspector(self, image: QImage) -> None:
        size = self.view.image_size()
        self.inspector.set_image_data(
            image, self.metadata, self.filepath, width=size.width(), height=size.height(),
        )

    # ------------------------------------------------------------------
    # Multi-page TIFF / ICO navigation
    # ------------------------------------------------------------------

    def go_to_page(self, page_index: int) -> None:
        if not self.filepath or self._page_count <= 1 or self._movie is not None:
            return
        target = max(0, min(page_index, self._page_count - 1))
        if target == self._page_index and self._is_loaded:
            return
        self._load_static_page(target)

    def prev_page(self) -> None:
        if self._page_index > 0:
            self.go_to_page(self._page_index - 1)

    def next_page(self) -> None:
        if self._page_index < self._page_count - 1:
            self.go_to_page(self._page_index + 1)

    # ------------------------------------------------------------------
    # Animated GIF / WebP controls
    # ------------------------------------------------------------------

    def _on_movie_frame(self, frame_number: int) -> None:
        if self._movie is None:
            return
        pixmap = self._movie.currentPixmap()
        if pixmap.isNull():
            return

        if not self.view.has_image():
            self.view.set_pixmap(pixmap)
            self.inspector.set_image_data(
                pixmap.toImage(),
                self.metadata,
                self.filepath,
                width=pixmap.width(),
                height=pixmap.height(),
            )
            self._update_info_label(pixmap.width(), pixmap.height())
        else:
            self.view.update_animation_pixmap(pixmap)
        self._update_animation_controls()

    def toggle_animation_play(self) -> None:
        if self._movie is None:
            return
        if self._movie_paused or self._movie.state() != QMovie.MovieState.Running:
            self._movie_paused = False
            self._movie.setPaused(False)
            if self._movie.state() != QMovie.MovieState.Running:
                self._movie.start()
        else:
            self._movie_paused = True
            self._movie.setPaused(True)
        self._update_animation_controls()

    def step_animation_frame(self, delta: int) -> None:
        if self._movie is None:
            return
        total = self._movie.frameCount()
        if total <= 1:
            return
        self._movie_paused = True
        self._movie.setPaused(True)
        curr = max(0, self._movie.currentFrameNumber())
        target = (curr + delta) % total
        self._movie.jumpToFrame(target)
        # Ensure view updates immediately even if QMovie coalesces frameChanged
        self._on_movie_frame(target)

    # ------------------------------------------------------------------
    # Inspector & Eyedropper
    # ------------------------------------------------------------------

    def set_inspector_visible(self, visible: bool) -> None:
        visible = bool(visible)
        self.inspector.setVisible(visible)
        if visible:
            self._load_full_resolution()  # histogram and pixel colours need the real pixels
        if self.btn_inspector.isChecked() != visible:
            self.btn_inspector.blockSignals(True)
            self.btn_inspector.setChecked(visible)
            self.btn_inspector.blockSignals(False)
        self._reposition_toolbar()

    def toggle_inspector(self) -> None:
        self.set_inspector_visible(not self.inspector.isVisible())

    def set_eyedropper_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.view.set_eyedropper_mode(enabled)
        if enabled:
            self._load_full_resolution()
        if self.btn_eyedropper.isChecked() != enabled:
            self.btn_eyedropper.blockSignals(True)
            self.btn_eyedropper.setChecked(enabled)
            self.btn_eyedropper.blockSignals(False)
        self.inspector.set_eyedropper_checked(enabled)
        if enabled and not self.inspector.isVisible():
            self.set_inspector_visible(True)

    def _on_pixel_hovered(self, info: object) -> None:
        if isinstance(info, PixelColorInfo) or info is None:
            self.inspector.set_pixel_color(info)

    def _on_pixel_picked(self, info: object) -> None:
        if isinstance(info, PixelColorInfo):
            self._status_flash = safe_tr("Copied %s", info.hex_rgb)
            self._refresh_info_label()
            self._flash_timer.start(1800)

    def _clear_status_flash(self) -> None:
        self._status_flash = ""
        self._refresh_info_label()

    def _on_zoom_changed(self, _zoom: float) -> None:
        self._refresh_info_label()

    def _extract_metadata(self) -> None:
        if not self.filepath:
            return
        self.metadata = extract_image_metadata(self.filepath)

    def _refresh_info_label(self) -> None:
        if not self._is_loaded or not self.view.has_image():
            return
        sz = self.view.image_size()
        if sz.width() > 0 and sz.height() > 0:
            self._update_info_label(sz.width(), sz.height())

    def _update_info_label(self, w: int, h: int) -> None:
        if not self._is_loaded:
            return
        file_size = os.path.getsize(self.filepath) if self.filepath and os.path.exists(self.filepath) else 0
        size_mb = file_size / (1024 * 1024)
        zoom_pct = int(round(self.view.current_zoom() * 100))
        parts = [
            f"{w} × {h} px",
            f"{zoom_pct}%",
            f"{size_mb:.2f} {tr('MB')} ({file_size:,} {tr('bytes')})",
        ]
        if self._page_count > 1 and self._movie is None:
            parts.append(safe_tr("Page %d / %d", self._page_index + 1, self._page_count))
        if self._decoder_used == EMBEDDED_DECODER:
            parts.append(tr("Preview"))
        if self._status_flash:
            parts.append(self._status_flash)
        self.info_lbl.setText(" | ".join(parts))

        # Hide EXIF popup button if no metadata beyond basic file info
        self.btn_exif.setVisible(has_exif_metadata(self.metadata))

    def zoom_in(self) -> None:
        self.view.zoom_in()

    def zoom_out(self) -> None:
        self.view.zoom_out()

    def reset_zoom(self) -> None:
        self.view.forget_zoom_choice()
        self.view.fit_to_window()

    def view_state(self) -> object:
        return self.view.zoom_choice()

    def restore_view_state(self, state: object) -> None:
        if isinstance(state, tuple) and len(state) == 2:
            self.view.restore_zoom_choice(state)

    def _load_failure_text(self) -> str:
        if self._missing_package:
            return safe_tr("This needs the optional Python package '%s'.", self._missing_package)
        return tr("Could not load image file.")

    def show_layers(self) -> None:
        """Show the layer tree of a Photoshop file."""
        from .layers_dialog import LayersDialog
        if self._layers:
            LayersDialog(self._layers, self).exec()

    def show_exif(self) -> None:
        if not self.metadata:
            return
        dialog = ExifDialog(self.metadata, self)
        dialog.exec()

    def summary_lines(self) -> list[str]:
        return [f"{key}: {value}" for key, value in self.metadata.items()]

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
            (self.btn_prev_page, tr("Previous Page")),
            (self.btn_next_page, tr("Next Page")),
            (self.btn_anim_prev, tr("Previous Frame")),
            (self.btn_anim_play, tr("Play/Pause Animation")),
            (self.btn_anim_next, tr("Next Frame")),
            (self.btn_eyedropper, tr("Eyedropper Color Picker")),
            (self.btn_raw, tr("Show the RAW data instead of the preview")),
            (self.btn_compare, tr("Compare")),
            (self.btn_print, tr("Print")),
            (self.btn_inspector, tr("Toggle Inspector")),
            (self.btn_layers, tr("Layers")),
            (self.btn_exif, tr("EXIF Metadata")),
        ]
        for btn, label in buttons:
            btn.setToolTip(label)
            btn.setAccessibleName(label)
        self.btn_layers.setText(tr("Layers"))

        if self.comparison is not None:
            self.comparison.retranslate_ui()
        self.inspector.retranslate_ui()
        self._update_page_controls()
        if self._movie is not None:
            self._update_animation_controls()

        if not self._is_loaded and not self.filepath:
            return
        if not self._is_loaded:
            if self._is_decoding_async:
                self.info_lbl.setText(tr("Loading image..."))
            elif self._error_kind == "special_file":
                self.info_lbl.setText(safe_tr("Skipped special file '%s': not a regular file", self.filepath))
            elif self._error_kind == "too_large":
                self.info_lbl.setText(f"{tr('Could not load image file.')} ({tr('Large File')})")
            else:
                self.info_lbl.setText(self._load_failure_text())
            return

        self._refresh_info_label()

    def _reposition_toolbar(self) -> None:
        tb_w = min(self._toolbar_natural_width(), max(self.view.width() - 20, 0))
        tb_w = max(tb_w, self.toolbar.minimumWidth())
        tb_h = self.toolbar.sizeHint().height()
        x = max(10, (self.view.width() - tb_w) // 2)
        y = max(10, self.view.height() - tb_h - 20)
        self.toolbar.setGeometry(x, y, tb_w, tb_h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reposition_toolbar()

    def _toolbar_natural_width(self) -> int:
        """Overlay width with every visible button shown, even those now in the overflow menu."""
        layout = self.toolbar.layout()
        widths = [w for _item, w in self._toolbar_overflow.item_widths() if w > 0]
        margins = layout.contentsMargins()
        return (
            margins.left() + margins.right() + sum(widths)
            + max(layout.spacing(), 0) * max(len(widths) - 1, 0)
        )

    def enterEvent(self, event) -> None:
        if self._is_loaded and not self._in_fullscreen and not self.is_comparing:
            self._reposition_toolbar()
            self.toolbar.show()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if QApplication.activePopupWidget() is None:
            self.toolbar.hide()
        super().leaveEvent(event)

    # ------------------------------------------------------------------
    # Keyboard & Fullscreen handling
    # ------------------------------------------------------------------

    def focus_content(self) -> None:
        self.view.setFocus()

    def handle_key_event(self, event: QKeyEvent) -> bool:
        plain = not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
        if plain and event.key() == Qt.Key.Key_Left:
            self.request_prev_file.emit()
            return True
        if plain and event.key() == Qt.Key.Key_Right:
            self.request_next_file.emit()
            return True
        if event.matches(QKeySequence.StandardKey.Print):
            self.print_image()
            return True
        return super().handle_key_event(event)

    def handle_escape(self) -> bool:
        if self.is_comparing:
            self.stop_comparison()
            return True
        return super().handle_escape()

    def _install_window_filter(self) -> None:
        win = self.window()
        if win is self._installed_window:
            return
        self._remove_window_filter()
        if win is not None and win is not self:
            win.installEventFilter(self)
            self._installed_window = win

    def _remove_window_filter(self) -> None:
        win = self._installed_window
        self._installed_window = None
        if win is not None:
            try:
                win.removeEventFilter(self)
            except RuntimeError:  # Window already deleted.
                pass

    def _sync_fullscreen_state(self) -> None:
        win = self.window()
        is_fs = bool(win is not None and win is not self and win.isFullScreen())
        if is_fs and not self._in_fullscreen:
            self._enter_fullscreen_mode()
        elif not is_fs and self._in_fullscreen:
            self._exit_fullscreen_mode()

    def _refit_for_viewport(self) -> None:
        if not self.view.has_image():
            return
        if self.view.is_fit_mode():
            self.view.fit_to_window()

    def _restore_view_cursor(self) -> None:
        if self.view._eyedropper_active:
            self.view.viewport().setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.view.viewport().unsetCursor()

    def _enter_fullscreen_mode(self) -> None:
        self._in_fullscreen = True
        self._fullscreen_idle_timer.stop()
        self.info_lbl.hide()
        self.toolbar.hide()
        self.chrome_visibility_requested.emit(False)
        self.view.setFocus()
        self._refit_for_viewport()
        self._refit_timer.start()

    def _exit_fullscreen_mode(self) -> None:
        self._in_fullscreen = False
        self._fullscreen_idle_timer.stop()
        self._restore_view_cursor()
        self.info_lbl.show()
        self.chrome_visibility_requested.emit(True)
        self._refit_for_viewport()
        self._refit_timer.start()

    def on_user_active(self) -> None:
        """Reveal overlay chrome on pointer movement in fullscreen and arm idle auto-hide."""
        if not self._in_fullscreen:
            return
        win = self.window()
        if win is None or not win.isFullScreen():
            return
        self._restore_view_cursor()
        if self._is_loaded:
            self._reposition_toolbar()
            self.toolbar.show()
        self.chrome_visibility_requested.emit(True)
        self._fullscreen_idle_timer.start()

    def _on_fullscreen_idle(self) -> None:
        """Hide overlay chrome and cursor after inactivity in fullscreen."""
        win = self.window()
        if not self._in_fullscreen or win is None or not win.isFullScreen():
            return
        if QApplication.activePopupWidget() is not None:
            self._fullscreen_idle_timer.start()
            return
        self.toolbar.hide()
        self.chrome_visibility_requested.emit(False)
        if not self.view._eyedropper_active:
            self.view.viewport().setCursor(Qt.CursorShape.BlankCursor)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._install_window_filter()
        self._sync_fullscreen_state()

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if watched is self._installed_window and event.type() == QEvent.Type.WindowStateChange:
            self._sync_fullscreen_state()
        return super().eventFilter(watched, event)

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
        self._cancel_pending_decode()
        self.stop_comparison()
        self._neighbors.clear()
        self._flash_timer.stop()
        self._fullscreen_idle_timer.stop()
        self._refit_timer.stop()
        self._remove_window_filter()
        self._in_fullscreen = False
        self._restore_view_cursor()
        self.slideshow_timer.stop()
        icon_color = getattr(self, "_icon_color", "#1C1C1E")
        self.btn_play.setIcon(_render_monochrome_toolbar_icon("play", icon_color, 16))
        self._stop_movie()
        self.set_eyedropper_mode(False)
        self.view.forget_zoom_choice()
        self.view.clear_image()
        self.inspector.clear()
        self._set_multipage_controls_visible(False)
        self._page_index = 0
        self._page_count = 1
        self._is_loaded = False
