"""
Image Editor Dialog.

Provides a rich editing interface for images (Crop, Heal, Annotation, etc.)
with a canvas that supports zooming, panning, and transparency rendering.
"""

from __future__ import annotations

import logging
import math
import os
import datetime
from enum import Enum
import numpy as np
from typing import Callable

from PySide6.QtCore import (
    QBuffer, QByteArray, QEvent, QEventLoop, QIODevice, Qt, QRectF, QSize, Signal, QObject,
    QRunnable, QThread, QThreadPool, QTimer, QPointF, QRect,
)
from PySide6.QtGui import (
    QPixmap, QImageReader, QPainter, QColor, QIcon, QImage,
    QTransform, QPainterPath, QPen, QFont, QKeySequence, QShortcut,
    QCloseEvent, QImageWriter, QUndoCommand, QUndoStack,
)
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QApplication,
    QGraphicsView, QGraphicsScene, QGraphicsItem, QGraphicsPixmapItem, QGraphicsTextItem,
    QGraphicsLineItem, QGraphicsRectItem, QGraphicsPathItem,
    QStackedWidget, QPushButton, QLabel, QMessageBox,
    QSlider, QColorDialog, QListWidget, QListWidgetItem, QGroupBox, QLineEdit, QComboBox,
    QProgressDialog, QScrollArea, QFrame, QSizePolicy,
)

from ..core.i18n import tr, safe_tr, on_language_changed
from ..core.jpeg_metadata import transplant_metadata
from ..core.theme_manager import ThemeManager
from ..utils.atomic_write import atomic_write_bytes
from ..utils.qt_utils import delete_thread_when_finished, safe_disconnect
from .image_editor_annotations import (
    AnnotationGeometryCommand,
    ResizableArrowAnnotation,
    ResizableFreehandAnnotation,
    ResizableRectAnnotation,
    ResizableTextAnnotation,
    extract_item_style,
    is_annotation_handle,
)
from .image_editor_color import ColorAdjustments, ColorTonePanel, apply_color_adjustments
from .image_editor_crop import CropOverlayItem, cursor_for_crop_mode, default_crop_rect
from .image_editor_export import ExifInspectorDialog, ImageExportDialog
from .window_geometry import clamp_window_to_screen, restore_window_geometry, save_window_geometry
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)
_JPEG_SAVE_QUALITY = 95
# Undo keeps full image snapshots; the step limit is derived from the image size
# so the history stays under this budget (and between these bounds).
_UNDO_MEMORY_BUDGET = 256 * 1024 * 1024
_UNDO_MIN_STEPS = 5
_UNDO_MAX_STEPS = 25
# 2x upscale is refused above this many output pixels (~64 MP, ~256 MB RGBA).
_MAX_UPSCALE_PIXELS = 64_000_000


def _undo_limit_for(image: QImage) -> int:
    per_step = max(1, image.sizeInBytes()) * 2  # before + after snapshot
    return max(_UNDO_MIN_STEPS, min(_UNDO_MAX_STEPS, _UNDO_MEMORY_BUDGET // per_step))


def _style_snapshot(item: object) -> tuple:
    """Everything the colour/width/font controls can change on an annotation."""
    if isinstance(item, QGraphicsTextItem):
        return ("text", item.toHtml(), QFont(item.font()), QColor(item.defaultTextColor()))
    if hasattr(item, "pen"):
        return ("shape", QPen(item.pen()))
    return ("other",)


def _style_restore(item: object, snapshot: tuple) -> None:
    if snapshot[0] == "text" and isinstance(item, QGraphicsTextItem):
        item.setFont(snapshot[2])
        item.setDefaultTextColor(snapshot[3])
        item.setHtml(snapshot[1])
    elif snapshot[0] == "shape" and hasattr(item, "setPen"):
        item.setPen(snapshot[1])
    if hasattr(item, "update_handle_positions"):
        item.update_handle_positions()


class _ImageChangeCommand(QUndoCommand):
    """A pixel change (crop, filter, mosaic...).

    The caller changes the image right after pushing; the result is captured at
    the first undo. The stack is strictly chronological, so the image shown at
    that moment is exactly this command's result.
    """

    def __init__(self, editor: "ImageEditorDialog", before: QImage, text: str) -> None:
        super().__init__(text)
        self._editor = editor
        self._before = before
        self._after: QImage | None = None
        self._applied = False

    def redo(self) -> None:
        if not self._applied:
            self._applied = True
            return
        if self._after is not None:
            self._editor._show_image(self._after)

    def undo(self) -> None:
        self._after = self._editor.current_image
        self._editor._show_image(self._before)


class _BakeCommand(QUndoCommand):
    """Flatten annotations and the watermark into the pixels (before a transform)."""

    def __init__(self, editor: "ImageEditorDialog") -> None:
        super().__init__("Flatten annotations")
        self._editor = editor
        self._items = list(editor._annotations)
        watermark = getattr(editor.canvas, "watermark_item", None)
        self._watermark_visible = bool(watermark is not None and watermark.isVisible())
        self._before = editor.current_image
        self._after = editor._render_annotated_image()

    def redo(self) -> None:
        self._editor._commit_baked_image(self._after)

    def undo(self) -> None:
        editor = self._editor
        for item, _label in self._items:
            if item.scene() is None:
                editor.canvas.scene.addItem(item)
        editor._annotations = list(self._items)
        editor._refresh_annotation_list()
        watermark = getattr(editor.canvas, "watermark_item", None)
        if watermark is not None:
            watermark.setVisible(self._watermark_visible)
        editor._show_image(self._before)


class _AnnotationCommand(QUndoCommand):
    """Add (``add=True``) or delete a vector annotation."""

    def __init__(self, editor: "ImageEditorDialog", item: object, label: str, add: bool) -> None:
        super().__init__("Add annotation" if add else "Delete annotation")
        self._editor = editor
        self._item = item
        self._label = label
        self._add = add
        self._index = -1

    def _attach(self) -> None:
        editor = self._editor
        if self._item.scene() is None:
            editor.canvas.scene.addItem(self._item)
        if all(item is not self._item for item, _ in editor._annotations):
            index = self._index if 0 <= self._index <= len(editor._annotations) else len(editor._annotations)
            editor._annotations.insert(index, (self._item, self._label))
        editor._refresh_annotation_list()

    def _detach(self) -> None:
        editor = self._editor
        for i, (item, _label) in enumerate(editor._annotations):
            if item is self._item:
                self._index = i
                del editor._annotations[i]
                break
        if self._item.scene() is not None:
            self._item.scene().removeItem(self._item)
        editor._refresh_annotation_list()

    def redo(self) -> None:
        self._attach() if self._add else self._detach()

    def undo(self) -> None:
        self._detach() if self._add else self._attach()


class _StyleCommand(QUndoCommand):
    """Colour, line width or font change on the selected annotations."""

    _ID = 7301

    def __init__(self, items: list, before: list[tuple], after: list[tuple], text: str) -> None:
        super().__init__(text)
        self._items = items
        self._before = before
        self._after = after

    def id(self) -> int:
        return self._ID

    def mergeWith(self, other: QUndoCommand) -> bool:
        # Dragging the width slider or font size spinner is one undo step.
        if not isinstance(other, _StyleCommand) or other.text() != self.text():
            return False
        if [id(i) for i in other._items] != [id(i) for i in self._items]:
            return False
        self._after = other._after
        return True

    def redo(self) -> None:
        for item, snap in zip(self._items, self._after, strict=True):
            _style_restore(item, snap)

    def undo(self) -> None:
        for item, snap in zip(self._items, self._before, strict=True):
            _style_restore(item, snap)


class _WatermarkVisibilityCommand(QUndoCommand):
    def __init__(self, item: QGraphicsItem, visible: bool) -> None:
        super().__init__("Add watermark" if visible else "Remove watermark")
        self._item = item
        self._visible = visible

    def redo(self) -> None:
        self._item.setVisible(self._visible)

    def undo(self) -> None:
        self._item.setVisible(not self._visible)


class _ImageJob(QThread):
    """Runs a slow image operation (OpenCV filter, inpaint, upscale) off the GUI thread."""

    def __init__(self, func: Callable[[QImage], QImage], image: QImage) -> None:
        super().__init__()
        self._func = func
        self._image = image
        self.result: QImage | None = None
        self.error = ""

    def run(self) -> None:
        try:
            self.result = self._func(self._image)
        except Exception as exc:  # reported to the user by the caller
            self.error = str(exc)


class CheckerboardScene(QGraphicsScene):
    """A QGraphicsScene that draws a standard checkerboard background for transparent images."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.square_size = 10
        self.color1 = QColor(255, 255, 255)
        self.color2 = QColor(204, 204, 204)
        self._disable_bg = False
        self.apply_theme()

    def apply_theme(self, is_dark: bool | None = None) -> None:
        """Update checkerboard square colors for Light/Dark theme polarity."""
        dark = ThemeManager.instance().is_dark() if is_dark is None else is_dark
        if dark:
            self.color1 = QColor(42, 46, 54)
            self.color2 = QColor(56, 61, 70)
        else:
            self.color1 = QColor(255, 255, 255)
            self.color2 = QColor(204, 204, 204)
        self.update()

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        if self._disable_bg:
            return

        """Draw the checkerboard pattern."""
        painter.save()
        painter.fillRect(rect, self.color1)

        left = math.floor(rect.left() / self.square_size) * self.square_size
        top = math.floor(rect.top() / self.square_size) * self.square_size
        right = math.ceil(rect.right())
        bottom = math.ceil(rect.bottom())

        for y in range(top, bottom, self.square_size):
            for x in range(left, right, self.square_size):
                if ((x // self.square_size) + (y // self.square_size)) % 2 != 0:
                    painter.fillRect(x, y, self.square_size, self.square_size, self.color2)

        painter.restore()

class ImageLoadSignals(QObject):
    finished = Signal(object) # emits QImage
    error = Signal(str)

class ImageLoadWorker(QRunnable):
    """Background worker to decode large images without freezing the UI."""
    def __init__(self, filepath: str):
        super().__init__()
        self.filepath = filepath
        self.signals = ImageLoadSignals()

    def run(self):
        reader = QImageReader(self.filepath)
        reader.setAutoTransform(True)
        img = reader.read()
        if img.isNull():
            self.signals.error.emit(reader.errorString())
        else:
            self.signals.finished.emit(img)



class ToolType(Enum):
    NONE = 0
    CROP = 1
    RECTANGLE = 2
    ARROW = 3
    FREEHAND = 4
    MOSAIC = 5
    TEXT = 6
    WATERMARK_BRUSH = 7
    WATERMARK_BOX = 8


class WatermarkPreset(Enum):
    TILED = "tiled"
    STAMP = "stamp"
    BANNER = "banner"
    SINGLE = "single"


class WatermarkPlacement(Enum):
    TILED = "tiled"
    CENTER = "center"
    BOTTOM_RIGHT = "bottom_right"
    TOP_LEFT = "top_left"
    FREE = "free"


class WatermarkGraphicsItem(QGraphicsItem):
    """Vector watermark preview overlay."""
    def __init__(self, bounds: QRectF, parent=None):
        super().__init__(parent)
        self.bounds = bounds
        self.preset = WatermarkPreset.TILED
        self.placement = WatermarkPlacement.TILED
        self.text = tr("DO NOT COPY")
        self.pixmap: QPixmap | None = None
        self.color = QColor(0, 0, 0)
        self.opacity = 0.3
        self.angle = 45.0
        self.font_size = 24
        self.font_family = ""
        self.setZValue(100)
        
    def boundingRect(self) -> QRectF:
        return self.bounds

    def set_bounds(self, bounds: QRectF):
        self.prepareGeometryChange()
        self.bounds = bounds
        self.update()

    def set_preset(self, preset: WatermarkPreset):
        self.preset = preset
        if preset == WatermarkPreset.TILED:
            self.angle = 45.0
            self.placement = WatermarkPlacement.TILED
        elif preset == WatermarkPreset.STAMP:
            self.angle = -12.0
            self.placement = WatermarkPlacement.CENTER
        elif preset == WatermarkPreset.BANNER:
            self.angle = 0.0
            self.placement = WatermarkPlacement.BOTTOM_RIGHT
        elif preset == WatermarkPreset.SINGLE:
            self.angle = 0.0
            self.placement = WatermarkPlacement.BOTTOM_RIGHT
        self.update()

    def set_text(self, text: str):
        self.text = text
        self.update()

    def set_pixmap(self, pixmap: QPixmap | None):
        self.pixmap = pixmap
        self.update()

    def set_color(self, color: QColor):
        self.color = color
        self.update()

    def set_opacity(self, opacity: float):
        self.opacity = max(0.0, min(1.0, opacity))
        self.update()

    def set_angle(self, angle: float):
        self.angle = angle
        self.update()

    def set_font_size(self, size: int):
        self.font_size = size
        self.update()

    def set_placement(self, placement: WatermarkPlacement):
        self.placement = placement
        if placement == WatermarkPlacement.FREE:
            self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        else:
            self.setFlags(QGraphicsItem.GraphicsItemFlag(0))
            self.setPos(0, 0)
        self.update()

    def _get_placement_coords(self, item_w: float, item_h: float, canvas_w: float, canvas_h: float) -> tuple[float, float]:
        margin = 30
        if self.placement == WatermarkPlacement.CENTER:
            return ((canvas_w - item_w) / 2, (canvas_h - item_h) / 2)
        elif self.placement == WatermarkPlacement.BOTTOM_RIGHT:
            return (canvas_w - item_w - margin, canvas_h - item_h - margin)
        elif self.placement == WatermarkPlacement.TOP_LEFT:
            return (margin, margin)
        elif self.placement == WatermarkPlacement.FREE:
            return ((canvas_w - item_w) / 2, (canvas_h - item_h) / 2)
        return ((canvas_w - item_w) / 2, (canvas_h - item_h) / 2)

    def paint(self, painter: QPainter, option, widget=None):
        if self.bounds.isEmpty() or self.opacity <= 0.0:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(self.opacity)

        font = QFont(self.font_family) if self.font_family else QFont()
        font.setPointSize(self.font_size)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(self.color))

        w = self.bounds.width()
        h = self.bounds.height()

        if self.pixmap and not self.pixmap.isNull():
            # Image Watermark
            pw = self.font_size * 6
            ph = int(self.pixmap.height() * (pw / max(1, self.pixmap.width())))
            scaled_pixmap = self.pixmap.scaled(pw, ph, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            
            if self.placement == WatermarkPlacement.TILED or self.preset == WatermarkPreset.TILED:
                step_x = pw + 100
                step_y = ph + 80
                for x in range(0, int(w) + step_x, step_x):
                    for y in range(0, int(h) + step_y, step_y):
                        painter.save()
                        painter.translate(x, y)
                        painter.rotate(self.angle)
                        painter.drawPixmap(-pw // 2, -ph // 2, scaled_pixmap)
                        painter.restore()
            else:
                x, y = self._get_placement_coords(pw, ph, w, h)
                painter.save()
                painter.translate(x + pw / 2, y + ph / 2)
                painter.rotate(self.angle)
                painter.drawPixmap(int(-pw / 2), int(-ph / 2), scaled_pixmap)
                painter.restore()

        elif self.preset == WatermarkPreset.STAMP:
            # Draw stamp
            stamp_w = max(180, int(self.font_size * 8))
            stamp_h = int(stamp_w * 0.65)
            x, y = self._get_placement_coords(stamp_w, stamp_h, w, h)

            painter.save()
            painter.translate(x + stamp_w / 2, y + stamp_h / 2)
            painter.rotate(self.angle)
            
            stamp_rect = QRectF(-stamp_w / 2, -stamp_h / 2, stamp_w, stamp_h)
            inner_rect = stamp_rect.adjusted(6, 6, -6, -6)
            
            pen = QPen(self.color, 3.5, Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawRoundedRect(stamp_rect, 10, 10)
            
            pen_inner = QPen(self.color, 1.5, Qt.PenStyle.SolidLine)
            painter.setPen(pen_inner)
            painter.drawRoundedRect(inner_rect, 6, 6)

            font_star = QFont(font)
            font_star.setPointSize(int(self.font_size * 0.75))
            painter.setFont(font_star)
            painter.drawText(QRectF(-stamp_w / 2, -stamp_h / 2 + 10, stamp_w, stamp_h * 0.3), Qt.AlignmentFlag.AlignCenter, "★ ★ ★")

            font_main = QFont(font)
            font_main.setPointSize(int(self.font_size * 0.85))
            painter.setFont(font_main)
            painter.drawText(QRectF(-stamp_w / 2, -stamp_h / 2 + stamp_h * 0.28, stamp_w, stamp_h * 0.4), Qt.AlignmentFlag.AlignCenter, self.text)

            today_str = datetime.date.today().isoformat()
            font_date = QFont(font)
            font_date.setPointSize(max(8, int(self.font_size * 0.55)))
            font_date.setBold(False)
            painter.setFont(font_date)
            painter.drawText(QRectF(-stamp_w / 2, -stamp_h / 2 + stamp_h * 0.68, stamp_w, stamp_h * 0.25), Qt.AlignmentFlag.AlignCenter, today_str)

            painter.restore()

        elif self.preset == WatermarkPreset.BANNER:
            banner_h = max(40, int(self.font_size * 2.2))
            banner_y = h - banner_h if self.placement != WatermarkPlacement.TOP_LEFT else 0
            banner_rect = QRectF(0, banner_y, w, banner_h)
            
            bg_color = QColor(self.color)
            bg_color.setAlpha(40)
            painter.fillRect(banner_rect, bg_color)
            
            painter.setPen(QPen(self.color, 2))
            painter.drawLine(0, int(banner_y), int(w), int(banner_y))
            painter.drawLine(0, int(banner_y + banner_h), int(w), int(banner_y + banner_h))
            
            painter.drawText(banner_rect, Qt.AlignmentFlag.AlignCenter, self.text)

        elif self.preset == WatermarkPreset.TILED or self.placement == WatermarkPlacement.TILED:
            fm = painter.fontMetrics()
            tw = max(100, fm.horizontalAdvance(self.text))
            th = max(30, fm.height())
            step_x = tw + 120
            step_y = th + 90
            
            diag = int(math.hypot(w, h))
            for x in range(-diag, diag * 2, step_x):
                for y in range(-diag, diag * 2, step_y):
                    painter.save()
                    painter.translate(x, y)
                    painter.rotate(self.angle)
                    painter.drawText(-tw // 2, th // 2, self.text)
                    painter.restore()

        else: # SINGLE
            fm = painter.fontMetrics()
            tw = max(50, fm.horizontalAdvance(self.text))
            th = max(20, fm.height())
            x, y = self._get_placement_coords(tw, th, w, h)
            
            painter.save()
            painter.translate(x + tw / 2, y + th / 2)
            painter.rotate(self.angle)
            painter.drawText(-tw // 2, th // 2, self.text)
            painter.restore()

        painter.restore()


# Human-readable names for annotation list display (resolved lazily at runtime)
def _tool_label(tool: "ToolType") -> str:
    return {
        ToolType.RECTANGLE: tr("Rectangle"),
        ToolType.ARROW:     tr("Arrow"),
        ToolType.FREEHAND:  tr("Freehand"),
        ToolType.TEXT:      tr("Text"),
    }.get(tool, "?")

class ImageCanvas(QGraphicsView):
    """Canvas view for displaying and interacting with the image."""

    # Emitted when a new annotation item is added (item, tool_type, label)
    annotation_added = Signal(object, object, str)
    # Emitted when an existing annotation finishes moving or resizing (item, before_state, after_state)
    annotation_geometry_changed = Signal(object, object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = CheckerboardScene(self)
        self.setScene(self.scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setMouseTracking(True)

        # Disable scrollbars, we will handle panning via drag
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.pixmap_item = None
        self._zoom = 1.0
        self.aspect_ratio: float | None = None

        self.current_tool = ToolType.NONE
        self.tool_start_pos = None
        self.current_item = None
        self._temp_no_drag: bool = False

        # Annotation settings
        self.anno_color = QColor(255, 0, 0)
        self.anno_width = 3
        self.anno_font_size = 24
        self.anno_font_family = "Arial"

        # Guide lines (hidden by default)
        guide_pen = QPen(QColor(0, 120, 215), 1, Qt.PenStyle.DashLine)
        self._guide_h = QGraphicsLineItem()
        self._guide_h.setPen(guide_pen)
        self._guide_h.setVisible(False)
        self._guide_h.setZValue(999)
        self.scene.addItem(self._guide_h)

        self._guide_v = QGraphicsLineItem()
        self._guide_v.setPen(guide_pen)
        self._guide_v.setVisible(False)
        self._guide_v.setZValue(999)
        self.scene.addItem(self._guide_v)

        # Counter for annotation labels
        self._anno_counters: dict[ToolType, int] = {}

        # Watermark item
        self.watermark_brush_size = 20
        self.watermark_item = WatermarkGraphicsItem(QRectF())
        self.watermark_item.setVisible(False)
        self.scene.addItem(self.watermark_item)

    def _on_item_geometry_changed(self, item: object, before: tuple, after: tuple) -> None:
        self.annotation_geometry_changed.emit(item, before, after)

    def _image_bounds(self) -> QRectF:
        if self.pixmap_item is not None:
            return self.pixmap_item.boundingRect()
        return self.scene.sceneRect()

    def ensure_crop_overlay(self) -> CropOverlayItem | None:
        """Create and show an interactive crop overlay if an image is loaded and none is active."""
        bounds = self._image_bounds()
        if bounds.isEmpty():
            return None
        if isinstance(self.current_item, CropOverlayItem):
            self.current_item.set_image_bounds(bounds)
            self.current_item.set_aspect_ratio(self.aspect_ratio)
            return self.current_item
        if self.current_item is not None:
            return None
        overlay = CropOverlayItem(bounds, default_crop_rect(bounds, self.aspect_ratio), aspect_ratio=self.aspect_ratio)
        self.scene.addItem(overlay)
        self.current_item = overlay
        return overlay

    def set_crop_aspect_ratio(self, ratio: float | None) -> None:
        """Update the crop aspect ratio and immediately refit an active CropOverlayItem."""
        self.aspect_ratio = ratio
        if isinstance(self.current_item, CropOverlayItem):
            self.current_item.set_aspect_ratio(ratio)

    def set_preview_image(self, img: QImage) -> None:
        """Update displayed pixels in place without resetting zoom/pan or undo history."""
        if img.isNull():
            return
        if (
            self.pixmap_item is not None
            and self.pixmap_item.pixmap().size() == img.size()
        ):
            self.pixmap_item.setPixmap(QPixmap.fromImage(img))
            self.viewport().update()
        else:
            self.set_image(img)

    def clear_temp_item(self) -> None:
        """Remove any transient tool overlay item (such as an unapplied crop box)."""
        if self.current_item is not None:
            if self.current_item.scene() is self.scene:
                self.scene.removeItem(self.current_item)
            self.current_item = None
        self.tool_start_pos = None
        self._hide_guides()

    def set_tool(self, tool: ToolType) -> None:
        prev_tool = self.current_tool
        self.current_tool = tool
        if tool == ToolType.NONE:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)

        # Clean up any temporary item / crop box whenever switching tools.
        if self.current_item is not None and tool != prev_tool:
            self.clear_temp_item()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.scene.apply_theme()
            self.viewport().update()

    def set_crop_mode(self, enabled: bool) -> None:
        self.set_tool(ToolType.CROP if enabled else ToolType.NONE)
        if enabled and self.current_item is None and self.pixmap_item is not None:
            self.ensure_crop_overlay()

    def load_image(self, filepath: str) -> None:
        """Asynchronously load the image to prevent UI freezing."""
        # Clean up existing image
        if self.pixmap_item:
            self.scene.removeItem(self.pixmap_item)
            self.pixmap_item = None
            
        worker = ImageLoadWorker(filepath)
        worker.signals.finished.connect(self._on_image_loaded)
        worker.signals.error.connect(self._on_image_error)
        QThreadPool.globalInstance().start(worker)

    def _on_image_loaded(self, img: QImage) -> None:
        self.set_image(img)
        
        # Notify parent dialog so it can store the original image
        dialog = self.window()
        if hasattr(dialog, '_on_image_loaded_callback'):
            dialog._on_image_loaded_callback(img)

    def set_image(self, img: QImage) -> None:
        pixmap = QPixmap.fromImage(img)
        if self.pixmap_item:
            self.scene.removeItem(self.pixmap_item)
            self.pixmap_item = None
        self.pixmap_item = QGraphicsPixmapItem(pixmap)
        self.pixmap_item.setZValue(-1)
        self.scene.addItem(self.pixmap_item)
        self.watermark_item.set_bounds(QRectF(0, 0, img.width(), img.height()))
        self.scene.setSceneRect(self.pixmap_item.boundingRect())
        self.zoom_fit_window()
        dialog = self.window()
        if hasattr(dialog, '_update_image_info_label'):
            dialog._update_image_info_label()
        if hasattr(dialog, '_sync_resize_inputs'):
            dialog._sync_resize_inputs()

    def zoom_in(self) -> None:
        self.scale(1.25, 1.25)
        self._zoom *= 1.25
        self._notify_zoom()

    def zoom_out(self) -> None:
        self.scale(0.8, 0.8)
        self._zoom *= 0.8
        self._notify_zoom()

    def zoom_actual_size(self) -> None:
        self.resetTransform()
        self._zoom = 1.0
        self._notify_zoom()

    def zoom_fit_window(self) -> None:
        if self.scene.sceneRect().isValid() and not self.scene.sceneRect().isEmpty():
            self.resetTransform()
            self.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            # The fitted scale may be limited by height (portrait images), so read it back.
            self._zoom = self.transform().m11()
            self._notify_zoom()

    def _notify_zoom(self) -> None:
        dialog = self.window()
        if hasattr(dialog, '_update_zoom_label'):
            dialog._update_zoom_label(self._zoom)

    def _on_image_error(self, err: str) -> None:
        import logging
        logging.getLogger(__name__).warning("Error loading image: %s", err)
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            QMessageBox.warning(self, tr("Error loading image"), err)

    def _update_guides(self, pos: QPointF) -> None:
        """Show crosshair guide lines at the given scene position."""
        sr = self.scene.sceneRect()
        self._guide_h.setLine(sr.left(), pos.y(), sr.right(), pos.y())
        self._guide_v.setLine(pos.x(), sr.top(), pos.x(), sr.bottom())
        self._guide_h.setVisible(True)
        self._guide_v.setVisible(True)

    def _hide_guides(self) -> None:
        self._guide_h.setVisible(False)
        self._guide_v.setVisible(False)

    def _next_label(self, tool: ToolType) -> str:
        self._anno_counters[tool] = self._anno_counters.get(tool, 0) + 1
        return f"{_tool_label(tool)} {self._anno_counters[tool]}"

    def _is_direct_manipulable(self, item: object) -> bool:
        if item is None:
            return False
        if is_annotation_handle(item):
            return True
        if item in (self.pixmap_item, self._guide_h, self._guide_v, self.current_item):
            return False
        if item is self.watermark_item:
            return bool(item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        if isinstance(item, QGraphicsItem):
            return bool(
                item.flags()
                & (QGraphicsItem.GraphicsItemFlag.ItemIsSelectable | QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
            )
        return False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            clicked_item = self.itemAt(event.pos())
            # Resize handles always take priority so selected annotations can be resized immediately.
            if is_annotation_handle(clicked_item):
                if self.dragMode() == QGraphicsView.DragMode.ScrollHandDrag:
                    self.setDragMode(QGraphicsView.DragMode.NoDrag)
                    self._temp_no_drag = True
                super().mousePressEvent(event)
                return

            if self.current_tool == ToolType.NONE:
                if self._is_direct_manipulable(clicked_item):
                    self.setDragMode(QGraphicsView.DragMode.NoDrag)
                    self._temp_no_drag = True
                    super().mousePressEvent(event)
                    return
                super().mousePressEvent(event)
                return

            self.tool_start_pos = self.mapToScene(event.pos())

            if self.current_tool == ToolType.CROP:
                bounds = self._image_bounds()
                if isinstance(self.current_item, CropOverlayItem):
                    hit = self.current_item.hit_test(self.tool_start_pos, self._zoom)
                    if hit is not None:
                        self.current_item.begin_drag(hit, self.tool_start_pos)
                        self.viewport().setCursor(cursor_for_crop_mode(hit))
                        self.tool_start_pos = None
                        return
                    # Clicked outside active crop rect: start drawing a fresh rect inside bounds.
                    if not bounds.isEmpty():
                        clamped = QPointF(
                            max(bounds.left(), min(self.tool_start_pos.x(), bounds.right())),
                            max(bounds.top(), min(self.tool_start_pos.y(), bounds.bottom())),
                        )
                        self.tool_start_pos = clamped
                        self.current_item.setRect(QRectF(clamped, clamped))
                    return
                if self.current_item is not None and self.current_item.scene() is self.scene:
                    self.scene.removeItem(self.current_item)
                if not bounds.isEmpty():
                    clamped = QPointF(
                        max(bounds.left(), min(self.tool_start_pos.x(), bounds.right())),
                        max(bounds.top(), min(self.tool_start_pos.y(), bounds.bottom())),
                    )
                    self.tool_start_pos = clamped
                    self.current_item = CropOverlayItem(
                        bounds,
                        QRectF(clamped, clamped),
                        aspect_ratio=self.aspect_ratio,
                    )
                else:
                    self.current_item = QGraphicsRectItem(QRectF(self.tool_start_pos, self.tool_start_pos))
                    self.current_item.setPen(QPen(QColor(0, 120, 215), 2, Qt.PenStyle.DashLine))
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.MOSAIC:
                if self.current_item:
                    self.scene.removeItem(self.current_item)
                self.current_item = QGraphicsRectItem(QRectF(self.tool_start_pos, self.tool_start_pos))
                self.current_item.setPen(QPen(QColor(100, 100, 100), 2, Qt.PenStyle.DotLine))
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.RECTANGLE:
                self.current_item = ResizableRectAnnotation(
                    QRectF(self.tool_start_pos, self.tool_start_pos),
                    on_geometry_changed=self._on_item_geometry_changed,
                )
                self.current_item.setPen(QPen(self.anno_color, self.anno_width))
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.FREEHAND:
                pen = QPen(
                    self.anno_color,
                    self.anno_width,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
                self.current_item = ResizableFreehandAnnotation(
                    QPainterPath(self.tool_start_pos),
                    pen=pen,
                    on_geometry_changed=self._on_item_geometry_changed,
                )
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.ARROW:
                pen = QPen(
                    self.anno_color,
                    self.anno_width,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
                self.current_item = ResizableArrowAnnotation(
                    self.tool_start_pos,
                    self.tool_start_pos,
                    pen=pen,
                    on_geometry_changed=self._on_item_geometry_changed,
                )
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.WATERMARK_BRUSH:
                self.current_item = QGraphicsPathItem()
                self.current_item.setPen(QPen(QColor(255, 0, 0, 150), self.watermark_brush_size,
                                              Qt.PenStyle.SolidLine,
                                              Qt.PenCapStyle.RoundCap,
                                              Qt.PenJoinStyle.RoundJoin))
                path = QPainterPath(self.tool_start_pos)
                self.current_item.setPath(path)
                self.current_item.setZValue(900)
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.WATERMARK_BOX:
                self.current_item = QGraphicsRectItem(QRectF(self.tool_start_pos, self.tool_start_pos))
                self.current_item.setPen(QPen(QColor(255, 0, 0), 2, Qt.PenStyle.DashLine))
                self.current_item.setZValue(900)
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.TEXT:
                item_at_click = self.scene.itemAt(self.tool_start_pos, self.transform())
                if isinstance(item_at_click, QGraphicsTextItem):
                    super().mousePressEvent(event)
                    return

                # Create an editable, movable, corner-scalable text item at click position
                text_item = ResizableTextAnnotation(
                    tr("Double-click to edit"),
                    on_geometry_changed=self._on_item_geometry_changed,
                )
                font = QFont(self.anno_font_family)
                font.setPointSize(self.anno_font_size)
                text_item.setFont(font)
                text_item.setDefaultTextColor(self.anno_color)
                text_item.setPos(self.tool_start_pos)
                self.scene.addItem(text_item)
                self.scene.clearSelection()
                text_item.setSelected(True)
                label = self._next_label(ToolType.TEXT)
                self.annotation_added.emit(text_item, ToolType.TEXT, label)
                return

            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.current_tool == ToolType.CROP and isinstance(self.current_item, CropOverlayItem):
            current_pos = self.mapToScene(event.pos())
            if self.current_item.is_dragging:
                self.current_item.update_drag(current_pos)
                return
            if self.tool_start_pos is None:
                hit = self.current_item.hit_test(current_pos, self._zoom)
                self.viewport().setCursor(cursor_for_crop_mode(hit))
                super().mouseMoveEvent(event)
                return
            bounds = self._image_bounds()
            clamped_pos = QPointF(
                max(bounds.left(), min(current_pos.x(), bounds.right())),
                max(bounds.top(), min(current_pos.y(), bounds.bottom())),
            ) if not bounds.isEmpty() else current_pos
            self._update_guides(clamped_pos)
            if self.aspect_ratio is not None and self.aspect_ratio > 0:
                dx = clamped_pos.x() - self.tool_start_pos.x()
                dy = clamped_pos.y() - self.tool_start_pos.y()
                sign_x = 1 if dx >= 0 else -1
                sign_y = 1 if dy >= 0 else -1
                target_w = abs(dx)
                target_h = target_w / self.aspect_ratio
                if abs(dy) < target_h and abs(dy) > 0:
                    target_h = abs(dy)
                    target_w = target_h * self.aspect_ratio
                adjusted_pos = QPointF(
                    self.tool_start_pos.x() + sign_x * target_w,
                    self.tool_start_pos.y() + sign_y * target_h,
                )
                rect = QRectF(self.tool_start_pos, adjusted_pos).normalized()
            else:
                rect = QRectF(self.tool_start_pos, clamped_pos).normalized()
            self.current_item.setRect(rect)
            return

        if self.current_tool != ToolType.NONE and self.tool_start_pos is not None and self.current_item:
            current_pos = self.mapToScene(event.pos())
            self._update_guides(current_pos)

            if self.current_tool in (ToolType.CROP, ToolType.MOSAIC, ToolType.RECTANGLE, ToolType.WATERMARK_BOX):
                if self.current_tool == ToolType.CROP and self.aspect_ratio is not None and self.aspect_ratio > 0:
                    dx = current_pos.x() - self.tool_start_pos.x()
                    dy = current_pos.y() - self.tool_start_pos.y()
                    sign_x = 1 if dx >= 0 else -1
                    sign_y = 1 if dy >= 0 else -1
                    target_w = abs(dx)
                    target_h = target_w / self.aspect_ratio
                    if abs(dy) < target_h and abs(dy) > 0:
                        target_h = abs(dy)
                        target_w = target_h * self.aspect_ratio
                    adjusted_pos = QPointF(self.tool_start_pos.x() + sign_x * target_w,
                                           self.tool_start_pos.y() + sign_y * target_h)
                    rect = QRectF(self.tool_start_pos, adjusted_pos).normalized()
                else:
                    rect = QRectF(self.tool_start_pos, current_pos).normalized()
                self.current_item.setRect(rect)

            elif self.current_tool in (ToolType.FREEHAND, ToolType.WATERMARK_BRUSH):
                path = self.current_item.path()
                path.lineTo(current_pos)
                self.current_item.setPath(path)

            elif self.current_tool == ToolType.ARROW:
                if isinstance(self.current_item, ResizableArrowAnnotation):
                    self.current_item.set_endpoints(self.tool_start_pos, current_pos)
                else:
                    path = QPainterPath(self.tool_start_pos)
                    path.lineTo(current_pos)
                    self.current_item.setPath(path)

            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._temp_no_drag:
            super().mouseReleaseEvent(event)
            self._temp_no_drag = False
            if self.current_tool == ToolType.NONE:
                self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            return

        if self.current_tool != ToolType.NONE and event.button() == Qt.MouseButton.LeftButton:
            self._hide_guides()
            if self.current_tool == ToolType.CROP and isinstance(self.current_item, CropOverlayItem):
                if self.current_item.is_dragging:
                    self.current_item.end_drag()
                self.tool_start_pos = None
                return
            if self.current_tool == ToolType.MOSAIC and self.current_item:
                rect = self.current_item.rect().toRect()
                self.scene.removeItem(self.current_item)
                self.current_item = None
                dialog = self.window()
                if hasattr(dialog, '_apply_mosaic'):
                    dialog._apply_mosaic(rect)
            elif self.current_tool == ToolType.WATERMARK_BRUSH and self.current_item:
                path_item = self.current_item
                self.scene.removeItem(self.current_item)
                self.current_item = None
                dialog = self.window()
                if hasattr(dialog, '_apply_brush_inpaint'):
                    dialog._apply_brush_inpaint(path_item)
            elif self.current_tool == ToolType.WATERMARK_BOX and self.current_item:
                rect = self.current_item.rect().toRect()
                self.scene.removeItem(self.current_item)
                self.current_item = None
                dialog = self.window()
                if hasattr(dialog, '_apply_box_inpaint'):
                    dialog._apply_box_inpaint(rect)
            elif self.current_tool not in (ToolType.CROP, ToolType.MOSAIC, ToolType.WATERMARK_BRUSH, ToolType.WATERMARK_BOX):
                # Persist the item, select it so handles are ready, and emit signal
                if self.current_item is not None:
                    item = self.current_item
                    if hasattr(item, "update_handle_positions"):
                        item.update_handle_positions()
                    label = self._next_label(self.current_tool)
                    self.annotation_added.emit(item, self.current_tool, label)
                    self.scene.clearSelection()
                    if isinstance(item, QGraphicsItem) and (item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable):
                        item.setSelected(True)
                self.current_item = None
            self.tool_start_pos = None
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        focus = self.scene.focusItem()
        editing_text = isinstance(focus, QGraphicsTextItem) and bool(
            focus.textInteractionFlags() & Qt.TextInteractionFlag.TextEditable
        )
        if not editing_text and (
            self.current_tool == ToolType.CROP or isinstance(self.current_item, CropOverlayItem)
        ):
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                dialog = self.window()
                if hasattr(dialog, '_apply_crop'):
                    dialog._apply_crop()
                    return
            elif event.key() == Qt.Key.Key_Escape:
                dialog = self.window()
                if hasattr(dialog, '_clear_active_crop_tool'):
                    dialog._clear_active_crop_tool()
                else:
                    self.set_crop_mode(False)
                return
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and not editing_text:
            dialog = self.window()
            if hasattr(dialog, '_delete_selected_annotation'):
                dialog._delete_selected_annotation()
                return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        """Handle zoom via Ctrl+Wheel."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
        else:
            super().wheelEvent(event)


class ImageEditorDialog(QMainWindow):
    """
    Non-modal image editor window with rich editing tools layout.
    """
    file_saved = Signal(str)
    closed = Signal()

    def __init__(self, filepath: str, parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.filepath = filepath
        self.filename = os.path.basename(filepath)
        self.setWindowTitle(tr("Image Editor") + " - " + self.filename)
        self.resize(1000, 700)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._closing = False
        self._clamped_on_show = False

        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Left Canvas & Status Bar Area
        left_widget = QWidget(self)
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        self.canvas = ImageCanvas(self)
        self.canvas.load_image(filepath)
        left_layout.addWidget(self.canvas, stretch=1)

        self.status_bar = self._create_status_bar()
        left_layout.addWidget(self.status_bar)

        main_layout.addWidget(left_widget, stretch=1)

        # 2. Right Side Panel
        right_panel = QWidget(self)
        self._right_panel = right_panel
        right_panel.setObjectName("ImageEditorRightPanel")
        right_panel.setFixedWidth(340)
        
        right_layout = QHBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # 2.a Settings Stacked Widget
        self.tools_stack = QStackedWidget(right_panel)
        
        self.current_image = QImage()
        self._original_image = QImage()
        self._fine_rot_base_image: QImage | None = None
        # One chronological history for pixel edits, transforms, annotations and the
        # watermark; its step limit is set from the image size once it has loaded.
        self._undo_stack = QUndoStack(self)
        self._undo_stack.setUndoLimit(_UNDO_MAX_STEPS)
        self._straighten_index: int | None = None
        # Track live annotation graphics items: list of (QGraphicsItem, label_str)
        self._annotations: list[tuple[object, str]] = []
        self._syncing_anno_selection: bool = False
        self._color_comparing_before: bool = False
        self._pending_color_adj: ColorAdjustments = ColorAdjustments()
        self._color_preview_timer = QTimer(self)
        self._color_preview_timer.setSingleShot(True)
        self._color_preview_timer.setInterval(40)
        self._color_preview_timer.timeout.connect(self._render_color_preview)

        # Tool panels (indices 0..3 preserved for existing tests; Color & Tone at index 4)
        self.panel_crop = self._create_crop_panel()
        self.panel_heal = self._create_heal_panel()
        self.panel_annotation = self._create_annotation_panel()
        self.panel_watermark = self._create_watermark_panel()
        self.panel_color = ColorTonePanel(
            icon_loader=self._get_icon,
            on_overwrite=self._save_overwrite,
            on_save_as=self._save_as,
            on_export=self._open_export_dialog,
            parent=self.tools_stack,
        )
        self.panel_color.adjustments_changed.connect(self._on_color_adjustments_changed)
        self.panel_color.apply_requested.connect(self._on_color_apply_requested)
        self.panel_color.reset_requested.connect(self._on_color_reset_requested)
        self.panel_color.before_after_toggled.connect(self._on_before_after_toggled)

        self.tools_stack.addWidget(self.panel_crop)
        self.tools_stack.addWidget(self.panel_heal)
        self.tools_stack.addWidget(self.panel_annotation)
        self.tools_stack.addWidget(self.panel_watermark)
        self.tools_stack.addWidget(self.panel_color)

        # Scroll the tool panels so small windows never clip their controls.
        tools_scroll = QScrollArea(right_panel)
        self._tools_scroll = tools_scroll
        tools_scroll.setWidgetResizable(True)
        tools_scroll.setFrameShape(QFrame.Shape.NoFrame)
        tools_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tools_scroll.setWidget(self.tools_stack)
        right_layout.addWidget(tools_scroll, stretch=1)
        self._init_tool_strip(right_panel, right_layout)
        main_layout.addWidget(right_panel)

        if not restore_window_geometry(self, "image_editor"):
            clamp_window_to_screen(self)

        self.tools_stack.currentChanged.connect(self._on_tool_panel_changed)

        # Wire annotation signals & bidirectional canvas<->list selection sync
        self.canvas.annotation_added.connect(self._on_annotation_added)
        self.canvas.annotation_geometry_changed.connect(self._on_annotation_geometry_changed)
        self.canvas.scene.selectionChanged.connect(self._on_canvas_selection_changed)

        # Undo / Redo keyboard shortcuts
        undo_sc = QShortcut(QKeySequence.StandardKey.Undo, self)
        undo_sc.activated.connect(self._undo)
        redo_sc = QShortcut(QKeySequence.StandardKey.Redo, self)
        redo_sc.activated.connect(self._redo)

        # Save, Export, EXIF & Viewport Shortcuts
        QShortcut(QKeySequence.StandardKey.Save, self).activated.connect(self._save_overwrite)
        QShortcut(QKeySequence.StandardKey.SaveAs, self).activated.connect(self._save_as)
        QShortcut(QKeySequence("Ctrl+Shift+E"), self).activated.connect(self._open_export_dialog)
        QShortcut(QKeySequence("Ctrl+I"), self).activated.connect(self._open_exif_inspector)
        QShortcut(QKeySequence.StandardKey.Close, self).activated.connect(self.close)
        QShortcut(QKeySequence.StandardKey.Copy, self).activated.connect(self._copy_to_clipboard)
        QShortcut(QKeySequence(Qt.Key.Key_0 | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_fit_window)
        QShortcut(QKeySequence(Qt.Key.Key_1 | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_actual_size)
        QShortcut(QKeySequence(Qt.Key.Key_Equal | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_in)
        QShortcut(QKeySequence(Qt.Key.Key_Minus | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_out)

        # Live theme & language change subscriptions
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected: bool = True
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    def _on_tool_panel_changed(self, _index: int) -> None:
        """Reset active canvas tool, unapplied color preview, and transient items when switching panels."""
        for attr in (
            "_btn_start_crop",
            "_btn_rect",
            "_btn_arrow",
            "_btn_free",
            "_btn_mosaic",
            "_btn_text",
            "_btn_brush_remove",
            "_btn_box_remove",
        ):
            btn = getattr(self, attr, None)
            if btn is not None and btn.isChecked():
                btn.blockSignals(True)
                btn.setChecked(False)
                btn.blockSignals(False)
        self._reset_color_preview_if_needed()
        self.canvas.set_tool(ToolType.NONE)

    def _on_theme_changed(self, _theme: str | None = None) -> None:
        canvas = getattr(self, "canvas", None)
        if canvas is not None:
            canvas.scene.apply_theme()
            canvas.viewport().update()

    def _get_icon(self, icon_name: str) -> QIcon:
        stem = icon_name[:-4] if icon_name.endswith(".png") else icon_name
        from .utils import get_app_icon_by_name
        styled = get_app_icon_by_name(stem, 32)
        if not styled.isNull():
            return styled
        base_dir = os.path.dirname(os.path.dirname(__file__))
        path = os.path.join(base_dir, "resources", "icons", icon_name)
        return QIcon(path)

    def _add_tool_button(self, layout: QVBoxLayout, text: str, icon_name: str, stack_index: int) -> QPushButton:
        btn = QPushButton()
        btn.setIcon(self._get_icon(icon_name))
        btn.setToolTip(text)
        btn.setIconSize(QSize(32, 32))
        btn.setFixedSize(56, 56)
        btn.clicked.connect(lambda _, idx=stack_index: self.tools_stack.setCurrentIndex(idx))
        layout.addWidget(btn)
        return btn

    def _init_tool_strip(self, right_panel: QWidget, right_layout: QHBoxLayout):
        self.icon_strip = QWidget(right_panel)
        self.icon_strip.setObjectName("ImageEditorIconStrip")
        self.icon_strip.setFixedWidth(64)
        strip_layout = QVBoxLayout(self.icon_strip)
        strip_layout.setContentsMargins(*insets("none", "lg"))
        strip_layout.setSpacing(space("md"))
        strip_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self._btn_tool_crop = self._add_tool_button(strip_layout, tr("Crop"), "image-crop.png", 0)
        self._btn_tool_heal = self._add_tool_button(strip_layout, tr("Heal"), "image-red-eye.png", 1)
        self._btn_tool_annotate = self._add_tool_button(strip_layout, tr("Annotate"), "draw-freehand.png", 2)
        self._btn_tool_watermark = self._add_tool_button(strip_layout, tr("Watermark"), "document-properties.png", 3)
        self._btn_tool_color = self._add_tool_button(strip_layout, tr("Color & Tone"), "choose-filter.png", 4)

        strip_layout.addStretch(1)

        # Quick utility actions (EXIF Inspector & Safe Export)
        self._btn_exif_info = QPushButton()
        self._btn_exif_info.setIcon(self._get_icon("cm_fileproperties.png"))
        self._btn_exif_info.setIconSize(QSize(24, 24))
        self._btn_exif_info.setFixedSize(48, 44)
        self._btn_exif_info.setToolTip(tr("EXIF & Image Metadata"))
        self._btn_exif_info.clicked.connect(self._open_exif_inspector)
        strip_layout.addWidget(self._btn_exif_info)

        self._btn_export_dlg = QPushButton()
        self._btn_export_dlg.setIcon(self._get_icon("document-save-as.png"))
        self._btn_export_dlg.setIconSize(QSize(24, 24))
        self._btn_export_dlg.setFixedSize(48, 44)
        self._btn_export_dlg.setToolTip(tr("Export…"))
        self._btn_export_dlg.clicked.connect(self._open_export_dialog)
        strip_layout.addWidget(self._btn_export_dlg)

        right_layout.addWidget(self.icon_strip)

    def _create_watermark_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        # Header with Title and Clear button
        header_layout = QHBoxLayout()
        self._lbl_wm_title = QLabel(tr("Watermark"))
        self._lbl_wm_title.setWordWrap(True)
        self._lbl_wm_title.setStyleSheet(f"font-weight: bold; font-size: {font_px('callout')}px;")
        header_layout.addWidget(self._lbl_wm_title, stretch=1)

        self._btn_wm_clear = QPushButton(tr("Clear"))
        self._btn_wm_clear.setFixedHeight(26)
        self._btn_wm_clear.setStyleSheet(f"padding: 2px 8px; font-size: {font_px('footnote')}px;")
        header_layout.addWidget(self._btn_wm_clear)
        layout.addLayout(header_layout)
        btn_clear = self._btn_wm_clear

        ICON_SZ = QSize(18, 18)

        def _btn(icon_name: str, label: str, checkable: bool = False) -> QPushButton:
            b = QPushButton(self._get_icon(icon_name), label)
            b.setCheckable(checkable)
            b.setIconSize(ICON_SZ)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            return b

        # Mode Switcher (Add Watermark vs Remove Watermark) - one button per line
        mode_layout = QVBoxLayout()
        mode_layout.setSpacing(space("xs"))
        self._btn_mode_add = _btn("document-properties.png", tr("Add Watermark"), checkable=True)
        self._btn_mode_add.setChecked(True)
        self._btn_mode_remove = _btn("image-red-eye.png", tr("Remove Watermark"), checkable=True)
        mode_layout.addWidget(self._btn_mode_add)
        mode_layout.addWidget(self._btn_mode_remove)
        layout.addLayout(mode_layout)
        btn_mode_add = self._btn_mode_add
        btn_mode_remove = self._btn_mode_remove

        # Container for Add mode
        widget_add = QWidget()
        add_layout = QVBoxLayout(widget_add)
        add_layout.setContentsMargins(0, 0, 0, 0)
        add_layout.setSpacing(space("sm"))

        # Presets
        self._lbl_wm_presets = QLabel(tr("Presets:"))
        self._lbl_wm_presets.setWordWrap(True)
        add_layout.addWidget(self._lbl_wm_presets)
        preset_layout = QVBoxLayout()
        preset_layout.setSpacing(space("xs"))
        self._btn_pre_tiled = _btn("document-properties.png", tr("Tiled Anti-Copy"))
        self._btn_pre_stamp = _btn("cm_checksumverify.png", tr("Confidential Stamp"))
        self._btn_pre_banner = _btn("cm_view.png", tr("Audit Banner"))
        self._btn_pre_single = _btn("image-crop.png", tr("Single Mark"))
        preset_layout.addWidget(self._btn_pre_tiled)
        preset_layout.addWidget(self._btn_pre_stamp)
        preset_layout.addWidget(self._btn_pre_banner)
        preset_layout.addWidget(self._btn_pre_single)
        add_layout.addLayout(preset_layout)
        btn_pre_tiled = self._btn_pre_tiled
        btn_pre_stamp = self._btn_pre_stamp
        btn_pre_banner = self._btn_pre_banner
        btn_pre_single = self._btn_pre_single

        # Content Source
        type_layout = QHBoxLayout()
        self._lbl_wm_type = QLabel(tr("Type:"))
        type_layout.addWidget(self._lbl_wm_type)
        self._combo_wm_type = QComboBox()
        self._combo_wm_type.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._combo_wm_type.setMinimumContentsLength(8)
        self._combo_wm_type.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._combo_wm_type.addItem(tr("Text Watermark"), "text")
        self._combo_wm_type.addItem(tr("Image Watermark"), "image")
        type_layout.addWidget(self._combo_wm_type, stretch=1)
        add_layout.addLayout(type_layout)
        combo_type = self._combo_wm_type

        initial_wm_text = tr("DO NOT COPY")
        self._txt_wm_input = QLineEdit(initial_wm_text)
        self._txt_wm_input.setPlaceholderText(tr("Enter watermark text..."))
        self._wm_preset_msgid: str | None = "DO NOT COPY"
        self._wm_preset_rendered: str = initial_wm_text
        add_layout.addWidget(self._txt_wm_input)
        txt_input = self._txt_wm_input

        self._btn_choose_img = _btn("document-open.png", tr("Choose Image..."))
        self._btn_choose_img.hide()
        add_layout.addWidget(self._btn_choose_img)
        btn_choose_img = self._btn_choose_img

        # Placement Dropdown
        place_layout = QVBoxLayout()
        place_layout.setSpacing(space("xxs"))
        self._lbl_wm_place = QLabel(tr("Placement:"))
        self._lbl_wm_place.setWordWrap(True)
        self._combo_wm_place = QComboBox()
        self._combo_wm_place.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._combo_wm_place.setMinimumContentsLength(8)
        self._combo_wm_place.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._combo_wm_place.addItem(tr("Tiled"), WatermarkPlacement.TILED)
        self._combo_wm_place.addItem(tr("Center"), WatermarkPlacement.CENTER)
        self._combo_wm_place.addItem(tr("Bottom Right"), WatermarkPlacement.BOTTOM_RIGHT)
        self._combo_wm_place.addItem(tr("Top Left"), WatermarkPlacement.TOP_LEFT)
        self._combo_wm_place.addItem(tr("Free Drag"), WatermarkPlacement.FREE)
        place_layout.addWidget(self._lbl_wm_place)
        place_layout.addWidget(self._combo_wm_place)
        add_layout.addLayout(place_layout)
        combo_place = self._combo_wm_place

        # Color Palette Row
        self._lbl_wm_color = QLabel(tr("Color:"))
        add_layout.addWidget(self._lbl_wm_color)
        color_layout = QHBoxLayout()
        color_layout.setSpacing(space("xxs"))
        
        btn_color_pick = QPushButton()
        btn_color_pick.setFixedSize(24, 24)
        btn_color_pick.setStyleSheet("background-color: #000000; border: 1px solid #999; border-radius: 3px;")

        def _preset_color(hex_color: str):
            btn = QPushButton()
            btn.setFixedSize(22, 22)
            btn.setStyleSheet(f"background-color: {hex_color}; border: 1px solid #ccc; border-radius: 3px;")
            btn.clicked.connect(lambda: set_active_color(QColor(hex_color)))
            return btn

        color_layout.addWidget(_preset_color("#000000"))
        color_layout.addWidget(_preset_color("#d9534f"))
        color_layout.addWidget(_preset_color("#0275d8"))
        color_layout.addWidget(_preset_color("#888888"))
        color_layout.addWidget(btn_color_pick)
        color_layout.addStretch()
        add_layout.addLayout(color_layout)

        # Opacity Slider
        opacity_layout = QVBoxLayout()
        opacity_layout.setSpacing(space("xxs"))
        self._lbl_wm_opacity = QLabel(f"{tr('Opacity:')} 30%")
        self._lbl_wm_opacity.setWordWrap(True)
        self._slider_opacity = QSlider(Qt.Orientation.Horizontal)
        self._slider_opacity.setRange(5, 100)
        self._slider_opacity.setValue(30)
        opacity_layout.addWidget(self._lbl_wm_opacity)
        opacity_layout.addWidget(self._slider_opacity)
        add_layout.addLayout(opacity_layout)
        opacity_label = self._lbl_wm_opacity
        slider_opacity = self._slider_opacity

        # Angle Slider
        angle_layout = QHBoxLayout()
        self._lbl_wm_angle = QLabel(f"{tr('Angle:')} 45°")
        self._slider_angle = QSlider(Qt.Orientation.Horizontal)
        self._slider_angle.setRange(-180, 180)
        self._slider_angle.setValue(45)
        angle_layout.addWidget(self._lbl_wm_angle)
        angle_layout.addWidget(self._slider_angle)
        add_layout.addLayout(angle_layout)
        angle_label = self._lbl_wm_angle
        slider_angle = self._slider_angle

        # Size Slider
        size_layout = QHBoxLayout()
        self._lbl_wm_size = QLabel(f"{tr('Size:')} 24pt")
        self._slider_size = QSlider(Qt.Orientation.Horizontal)
        self._slider_size.setRange(10, 80)
        self._slider_size.setValue(24)
        size_layout.addWidget(self._lbl_wm_size)
        size_layout.addWidget(self._slider_size)
        add_layout.addLayout(size_layout)
        size_label = self._lbl_wm_size
        slider_size = self._slider_size

        layout.addWidget(widget_add)

        # Container for Remove mode
        widget_remove = QWidget()
        remove_layout = QVBoxLayout(widget_remove)
        remove_layout.setContentsMargins(0, 0, 0, 0)
        remove_layout.setSpacing(space("sm"))
        widget_remove.hide()

        self._lbl_wm_removal = QLabel(tr("Removal Tools:"))
        self._lbl_wm_removal.setWordWrap(True)
        remove_layout.addWidget(self._lbl_wm_removal)
        self._btn_brush_remove = _btn("draw-freehand.png", tr("Manual Brush"), checkable=True)
        self._btn_box_remove = _btn("image-crop.png", tr("Smart Box"), checkable=True)
        remove_layout.addWidget(self._btn_brush_remove)
        remove_layout.addWidget(self._btn_box_remove)
        btn_brush_remove = self._btn_brush_remove
        btn_box_remove = self._btn_box_remove

        # Brush Size
        b_size_layout = QHBoxLayout()
        self._lbl_brush_size = QLabel(f"{tr('Brush:')} 20px")
        self._slider_brush_size = QSlider(Qt.Orientation.Horizontal)
        self._slider_brush_size.setRange(5, 60)
        self._slider_brush_size.setValue(20)
        b_size_layout.addWidget(self._lbl_brush_size)
        b_size_layout.addWidget(self._slider_brush_size)
        remove_layout.addLayout(b_size_layout)
        b_size_label = self._lbl_brush_size
        slider_brush_size = self._slider_brush_size

        layout.addWidget(widget_remove)

        layout.addStretch(1)

        # Save row
        action_layout = QVBoxLayout()
        action_layout.setSpacing(space("xs"))
        self._btn_wm_overwrite = _btn("document-save.png",    tr("Overwrite"))
        self._btn_wm_save_as   = _btn("document-save-as.png", tr("Save As"))
        self._btn_wm_overwrite.clicked.connect(self._save_overwrite)
        self._btn_wm_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(self._btn_wm_overwrite)
        action_layout.addWidget(self._btn_wm_save_as)
        layout.addLayout(action_layout)

        # Wire Mode switching
        def _switch_mode(is_add: bool):
            btn_mode_add.setChecked(is_add)
            btn_mode_remove.setChecked(not is_add)
            widget_add.setVisible(is_add)
            widget_remove.setVisible(not is_add)
            if is_add:
                self.canvas.set_tool(ToolType.NONE)
                self._set_watermark_visible(True)
            else:
                self._set_watermark_visible(False)
                if not btn_brush_remove.isChecked() and not btn_box_remove.isChecked():
                    btn_brush_remove.setChecked(True)
                    self.canvas.set_tool(ToolType.WATERMARK_BRUSH)

        btn_mode_add.clicked.connect(lambda: _switch_mode(True))
        btn_mode_remove.clicked.connect(lambda: _switch_mode(False))

        # Clear button
        def _on_clear_watermark():
            self._set_watermark_visible(False)
            self.canvas.watermark_item.set_pixmap(None)
            self.canvas.set_tool(ToolType.NONE)
            if btn_brush_remove.isChecked():
                btn_brush_remove.setChecked(False)
            if btn_box_remove.isChecked():
                btn_box_remove.setChecked(False)

        btn_clear.clicked.connect(_on_clear_watermark)

        # Helper to activate watermark
        def _ensure_watermark_active():
            self._set_watermark_visible(True)

        def _on_type_changed(idx: int):
            t = combo_type.itemData(idx)
            if t == "image":
                txt_input.hide()
                btn_choose_img.show()
            else:
                btn_choose_img.hide()
                txt_input.show()
                self.canvas.watermark_item.set_pixmap(None)

        combo_type.currentIndexChanged.connect(_on_type_changed)

        def _on_text_changed(txt: str):
            if txt != self._wm_preset_rendered:
                self._wm_preset_msgid = None
            _ensure_watermark_active()
            self.canvas.watermark_item.set_text(txt)

        txt_input.textChanged.connect(_on_text_changed)

        def _on_opacity_changed(val: int):
            _ensure_watermark_active()
            opacity_label.setText(f"{tr('Opacity:')} {val}%")
            self.canvas.watermark_item.set_opacity(val / 100.0)

        slider_opacity.valueChanged.connect(_on_opacity_changed)

        def _on_angle_changed(val: int):
            _ensure_watermark_active()
            angle_label.setText(f"{tr('Angle:')} {val}°")
            self.canvas.watermark_item.set_angle(float(val))

        slider_angle.valueChanged.connect(_on_angle_changed)

        def _on_size_changed(val: int):
            _ensure_watermark_active()
            size_label.setText(f"{tr('Size:')} {val}pt")
            self.canvas.watermark_item.set_font_size(val)

        slider_size.valueChanged.connect(_on_size_changed)

        def set_active_color(col: QColor):
            _ensure_watermark_active()
            btn_color_pick.setStyleSheet(f"background-color: {col.name()}; border: 1px solid #999; border-radius: 3px;")
            self.canvas.watermark_item.set_color(col)

        def _pick_custom_color():
            col = QColorDialog.getColor(self.canvas.watermark_item.color, self, tr("Choose Color"))
            if col.isValid():
                set_active_color(col)

        btn_color_pick.clicked.connect(_pick_custom_color)

        def _on_place_changed(idx: int):
            _ensure_watermark_active()
            place = combo_place.itemData(idx)
            self.canvas.watermark_item.set_placement(place)

        combo_place.currentIndexChanged.connect(_on_place_changed)

        # Presets
        def _apply_preset(
            preset: WatermarkPreset,
            text: str,
            angle: int,
            place: WatermarkPlacement,
            preset_msgid: str | None = None,
        ):
            _ensure_watermark_active()
            combo_type.setCurrentIndex(0)
            self.canvas.watermark_item.set_pixmap(None)
            self.canvas.watermark_item.set_preset(preset)
            self.canvas.watermark_item.set_text(text)
            self.canvas.watermark_item.set_angle(angle)
            self.canvas.watermark_item.set_placement(place)
            self._wm_preset_msgid = preset_msgid
            self._wm_preset_rendered = text
            txt_input.setText(text)
            slider_angle.setValue(angle)
            for i in range(combo_place.count()):
                if combo_place.itemData(i) == place:
                    combo_place.setCurrentIndex(i)
                    break

        btn_pre_tiled.clicked.connect(
            lambda: _apply_preset(WatermarkPreset.TILED, tr("DO NOT COPY"), 45, WatermarkPlacement.TILED, "DO NOT COPY")
        )
        btn_pre_stamp.clicked.connect(
            lambda: _apply_preset(WatermarkPreset.STAMP, tr("CONFIDENTIAL"), -15, WatermarkPlacement.CENTER, "CONFIDENTIAL")
        )
        btn_pre_banner.clicked.connect(
            lambda: _apply_preset(WatermarkPreset.BANNER, tr("FOR AUDIT ONLY"), 0, WatermarkPlacement.BOTTOM_RIGHT, "FOR AUDIT ONLY")
        )
        btn_pre_single.clicked.connect(
            lambda: _apply_preset(WatermarkPreset.SINGLE, tr("SAMPLE"), 0, WatermarkPlacement.BOTTOM_RIGHT, "SAMPLE")
        )

        # Choose image
        def _choose_img():
            from PySide6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(self, tr("Choose Image..."), "", tr("Images (*.png *.jpg *.jpeg *.bmp *.svg)"))
            if path:
                pm = QPixmap(path)
                if not pm.isNull():
                    _ensure_watermark_active()
                    self.canvas.watermark_item.set_pixmap(pm)

        btn_choose_img.clicked.connect(_choose_img)

        # Wire Remove mode tools
        def _toggle_brush(checked: bool):
            if checked:
                btn_box_remove.setChecked(False)
                self.canvas.set_tool(ToolType.WATERMARK_BRUSH)
            else:
                self.canvas.set_tool(ToolType.NONE)

        def _toggle_box(checked: bool):
            if checked:
                btn_brush_remove.setChecked(False)
                self.canvas.set_tool(ToolType.WATERMARK_BOX)
            else:
                self.canvas.set_tool(ToolType.NONE)

        btn_brush_remove.toggled.connect(_toggle_brush)
        btn_box_remove.toggled.connect(_toggle_box)

        def _on_brush_size(val: int):
            b_size_label.setText(f"{tr('Brush:')} {val}px")
            self.canvas.watermark_brush_size = val

        slider_brush_size.valueChanged.connect(_on_brush_size)

        return panel

    def _apply_brush_inpaint(self, path_item: QGraphicsPathItem):
        if self.current_image.isNull():
            return
        w, h = self.current_image.width(), self.current_image.height()
        mask_img = QImage(w, h, QImage.Format.Format_Grayscale8)
        mask_img.fill(0)
        
        painter = QPainter(mask_img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(255, 255, 255), self.canvas.watermark_brush_size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path_item.path())
        painter.end()
        
        ptr = mask_img.bits()
        bpl = mask_img.bytesPerLine()
        mask_arr = np.frombuffer(ptr, np.uint8).reshape((h, bpl))[:, :w].copy()
        
        from atbcmder.utils import cv_tools

        def job(image: QImage) -> QImage:
            return cv_tools.cv_to_qimage(cv_tools.inpaint_mask(cv_tools.qimage_to_cv(image), mask_arr))

        self._apply_image_job(tr("Removing watermark…"), "Remove watermark", job)

    def _apply_box_inpaint(self, rect: QRect):
        if self.current_image.isNull() or rect.width() <= 0 or rect.height() <= 0:
            return
        img_rect = rect.intersected(self.current_image.rect())
        if img_rect.width() <= 0 or img_rect.height() <= 0:
            return
        from atbcmder.utils import cv_tools
        box = (img_rect.x(), img_rect.y(), img_rect.width(), img_rect.height())

        def job(image: QImage) -> QImage:
            return cv_tools.cv_to_qimage(cv_tools.inpaint_smart_rect(cv_tools.qimage_to_cv(image), box))

        self._apply_image_job(tr("Removing watermark…"), "Remove watermark", job)

    def _set_watermark_visible(self, visible: bool) -> None:
        """Show or hide the watermark as an undoable step (no-op if unchanged)."""
        item = self.canvas.watermark_item
        if item.isVisible() != visible:
            self._undo_stack.push(_WatermarkVisibilityCommand(item, visible))

    def _create_heal_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        self._lbl_heal_title = QLabel(tr("Touch-up / Healing"))
        self._lbl_heal_title.setWordWrap(True)
        self._lbl_heal_title.setStyleSheet(f"font-weight: bold; font-size: {font_px('callout')}px; margin-bottom: 4px;")
        layout.addWidget(self._lbl_heal_title)

        # Intensity Slider
        intensity_layout = QVBoxLayout()
        intensity_layout.setSpacing(space("xxs"))
        self._lbl_intensity = QLabel(f"{tr('Intensity:')} 60%")
        self._lbl_intensity.setWordWrap(True)
        self._slider_intensity = QSlider(Qt.Orientation.Horizontal)
        self._slider_intensity.setRange(10, 100)
        self._slider_intensity.setValue(60)
        intensity_layout.addWidget(self._lbl_intensity)
        intensity_layout.addWidget(self._slider_intensity)
        layout.addLayout(intensity_layout)
        slider_intensity = self._slider_intensity
        lbl_intensity = self._lbl_intensity

        slider_intensity.valueChanged.connect(lambda val: lbl_intensity.setText(f"{tr('Intensity:')} {val}%"))

        ICON_SZ = QSize(18, 18)

        def _btn(icon_name: str, label: str) -> QPushButton:
            b = QPushButton(self._get_icon(icon_name), label)
            b.setIconSize(ICON_SZ)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            return b

        # Action buttons
        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(space("xs"))

        self._btn_contrast = _btn("cm_checksumverify.png", tr("Contrast Enhance"))
        self._btn_contrast.clicked.connect(lambda: self._apply_cv_filter("text_contrast_enhance", slider_intensity.value() / 100.0))
        btn_layout.addWidget(self._btn_contrast)

        self._btn_bw = _btn("document-properties.png", tr("B&W Document"))
        self._btn_bw.clicked.connect(lambda: self._apply_cv_filter("text_bw_document"))
        btn_layout.addWidget(self._btn_bw)

        self._btn_soft = _btn("cm_view.png", tr("Soft Enhance"))
        self._btn_soft.clicked.connect(lambda: self._apply_cv_filter("soft_enhance", slider_intensity.value() / 100.0))
        btn_layout.addWidget(self._btn_soft)

        self._btn_beautify = _btn("image-red-eye.png", tr("Portrait Beautify"))
        self._btn_beautify.clicked.connect(lambda: self._apply_cv_filter("portrait_beautify", slider_intensity.value() / 100.0))
        btn_layout.addWidget(self._btn_beautify)

        self._btn_upscale = _btn("zoom-in.png", tr("2x HD Upscale"))
        self._btn_upscale.clicked.connect(lambda: self._apply_cv_filter("hd_upscale_lanczos"))
        btn_layout.addWidget(self._btn_upscale)

        layout.addLayout(btn_layout)
        layout.addStretch()

        # Save row
        action_layout = QVBoxLayout()
        action_layout.setSpacing(space("xs"))
        self._btn_heal_overwrite = _btn("document-save.png",    tr("Overwrite"))
        self._btn_heal_save_as   = _btn("document-save-as.png", tr("Save As"))
        self._btn_heal_overwrite.clicked.connect(self._save_overwrite)
        self._btn_heal_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(self._btn_heal_overwrite)
        action_layout.addWidget(self._btn_heal_save_as)
        layout.addLayout(action_layout)

        return panel

    def _apply_cv_filter(self, filter_name: str, intensity: float | None = None):
        if self.current_image.isNull():
            return
        if filter_name == "hd_upscale_lanczos":
            out_pixels = self.current_image.width() * self.current_image.height() * 4
            if out_pixels > _MAX_UPSCALE_PIXELS:
                QMessageBox.information(
                    self, tr("Image Too Large"),
                    tr("This image is too large to upscale 2x. Resize it smaller first."),
                )
                return
        from atbcmder.utils import cv_tools
        func = getattr(cv_tools, filter_name)

        def job(image: QImage) -> QImage:
            mat = cv_tools.qimage_to_cv(image)
            if intensity is not None and filter_name in ("text_contrast_enhance", "soft_enhance", "portrait_beautify"):
                return cv_tools.cv_to_qimage(func(mat, intensity=intensity))
            return cv_tools.cv_to_qimage(func(mat))

        self._apply_image_job(tr("Applying filter…"), "Apply filter", job)

    def _apply_image_job(self, progress_text: str, undo_text: str, job: Callable[[QImage], QImage]) -> bool:
        """Run *job* on a copy of the image in a worker thread, behind a cancellable progress dialog.

        The result replaces the image (one undo step) unless the user cancelled
        or the job failed. Returns True when the image changed.
        """
        worker = _ImageJob(job, self.current_image.copy())
        dlg = QProgressDialog(progress_text, tr("Cancel"), 0, 0, self)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(300)
        loop = QEventLoop(self)
        state = {"done": False}

        def _finished() -> None:
            state["done"] = True
            loop.quit()

        worker.finished.connect(_finished)
        dlg.canceled.connect(loop.quit)
        worker.start()
        if not state["done"]:
            loop.exec()
        cancelled = not state["done"] and not worker.isFinished()
        dlg.close()
        dlg.deleteLater()
        if cancelled:
            # OpenCV cannot be interrupted: let the thread finish and drop its result.
            delete_thread_when_finished(worker)
            return False
        worker.wait()
        result, error = worker.result, worker.error
        worker.deleteLater()
        if error or result is None or result.isNull():
            _log.error("Image operation failed: %s", error)
            QMessageBox.warning(self, tr("Error"), safe_tr("Filter failed: %s", error or tr("Unknown error")))
            return False
        self._push_undo(undo_text)
        self._show_image(result)
        return True

    def _create_crop_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        self._lbl_crop_title = QLabel(tr("Crop & Transform"))
        self._lbl_crop_title.setWordWrap(True)
        self._lbl_crop_title.setStyleSheet(f"font-weight: bold; font-size: {font_px('callout')}px; margin-bottom: 4px;")
        layout.addWidget(self._lbl_crop_title)

        ICON_SZ = QSize(18, 18)

        def _btn(icon_name: str, label: str, checkable: bool = False) -> QPushButton:
            b = QPushButton(self._get_icon(icon_name), label)
            b.setCheckable(checkable)
            b.setIconSize(ICON_SZ)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            return b

        # Crop row
        crop_layout = QVBoxLayout()
        crop_layout.setSpacing(space("xs"))

        ratio_layout = QVBoxLayout()
        ratio_layout.setSpacing(space("xxs"))
        self._lbl_aspect_ratio = QLabel(tr("Aspect Ratio:"))
        self._lbl_aspect_ratio.setWordWrap(True)
        ratio_layout.addWidget(self._lbl_aspect_ratio)
        self._combo_ratio = QComboBox()
        self._combo_ratio.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._combo_ratio.setMinimumContentsLength(8)
        self._combo_ratio.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._combo_ratio.addItem(tr("Freeform"), None)
        self._combo_ratio.addItem("1:1", 1.0)
        self._combo_ratio.addItem("4:3", 4.0 / 3.0)
        self._combo_ratio.addItem("16:9", 16.0 / 9.0)
        self._combo_ratio.addItem("3:2", 3.0 / 2.0)
        self._combo_ratio.addItem("9:16", 9.0 / 16.0)
        ratio_layout.addWidget(self._combo_ratio)
        crop_layout.addLayout(ratio_layout)
        combo_ratio = self._combo_ratio

        combo_ratio.currentIndexChanged.connect(lambda idx: self.canvas.set_crop_aspect_ratio(combo_ratio.itemData(idx)))

        self._btn_start_crop = _btn("image-crop.png", tr("Select Area"), checkable=True)
        self._btn_apply_crop = _btn("edit-cut.png",   tr("Apply Crop"))
        crop_layout.addWidget(self._btn_start_crop)
        crop_layout.addWidget(self._btn_apply_crop)
        layout.addLayout(crop_layout)
        btn_start_crop = self._btn_start_crop
        btn_apply_crop = self._btn_apply_crop

        # ── Resize Image section ────────────────────────────────────
        from PySide6.QtWidgets import QSpinBox, QGroupBox, QRadioButton, QButtonGroup
        self._resize_group = QGroupBox(tr("Resize Image"))
        self._resize_group.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        resize_group = self._resize_group
        resize_group_layout = QVBoxLayout(resize_group)
        resize_group_layout.setContentsMargins(*insets("md"))
        resize_group_layout.setSpacing(space("sm"))

        # Mode selector: stack vertically so long localized labels never clip.
        mode_row = QVBoxLayout()
        mode_row.setSpacing(space("xs"))
        self._radio_proportional = QRadioButton(tr("Proportional"))
        self._radio_proportional.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._radio_custom_size  = QRadioButton(tr("Custom Size"))
        self._radio_custom_size.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._radio_proportional.setChecked(True)
        self._resize_mode_group = QButtonGroup(resize_group)
        self._resize_mode_group.addButton(self._radio_proportional, 0)
        self._resize_mode_group.addButton(self._radio_custom_size,  1)
        mode_row.addWidget(self._radio_proportional)
        mode_row.addWidget(self._radio_custom_size)
        resize_group_layout.addLayout(mode_row)

        # W × H inputs
        wh_layout = QHBoxLayout()
        wh_layout.setSpacing(space("xs"))

        self._lbl_w = QLabel(tr("W:"))
        wh_layout.addWidget(self._lbl_w)
        self._spin_resize_w = QSpinBox()
        self._spin_resize_w.setRange(1, 32768)
        self._spin_resize_w.setMinimumWidth(0)
        self._spin_resize_w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._spin_resize_w.setValue(self.current_image.width() if not self.current_image.isNull() else 100)
        wh_layout.addWidget(self._spin_resize_w, stretch=1)

        self._lbl_h = QLabel(tr("H:"))
        wh_layout.addWidget(self._lbl_h)
        self._spin_resize_h = QSpinBox()
        self._spin_resize_h.setRange(1, 32768)
        self._spin_resize_h.setMinimumWidth(0)
        self._spin_resize_h.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._spin_resize_h.setValue(self.current_image.height() if not self.current_image.isNull() else 100)
        wh_layout.addWidget(self._spin_resize_h, stretch=1)

        resize_group_layout.addLayout(wh_layout)

        # Scale % row (only meaningful in Proportional mode)
        scale_row = QHBoxLayout()
        scale_row.setSpacing(space("xs"))
        self._lbl_scale = QLabel(tr("Scale:"))
        scale_row.addWidget(self._lbl_scale)
        self._spin_scale = QSpinBox()
        self._spin_scale.setRange(1, 1000)
        self._spin_scale.setValue(100)
        self._spin_scale.setSuffix("%")
        self._spin_scale.setFixedWidth(80)
        scale_row.addWidget(self._spin_scale)
        scale_row.addStretch()
        resize_group_layout.addLayout(scale_row)

        # Quick preset buttons: 25%, 50%, 75%, 150%, 200%
        preset_row = QHBoxLayout()
        preset_row.setSpacing(space("xxs"))

        def _preset_btn(pct: int) -> QPushButton:
            b = QPushButton(f"{pct}%")
            b.setFixedHeight(22)
            b.setMinimumWidth(0)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            b.setStyleSheet(f"padding: 0 2px; font-size: {font_px('caption')}px;")
            b.clicked.connect(lambda: self._on_resize_preset(pct))
            return b

        self._preset_btns: list[QPushButton] = []
        for pct in (25, 50, 75, 150, 200):
            pb = _preset_btn(pct)
            preset_row.addWidget(pb)
            self._preset_btns.append(pb)
        resize_group_layout.addLayout(preset_row)

        # Wire mode switch
        def _on_resize_mode_changed():
            proportional = self._radio_proportional.isChecked()
            self._spin_scale.setEnabled(proportional)
            self._lbl_scale.setEnabled(proportional)
            for pb in self._preset_btns:
                pb.setEnabled(proportional)
            if proportional:
                # Re-sync H from current W to restore ratio
                self._on_resize_w_changed(self._spin_resize_w.value())

        self._radio_proportional.toggled.connect(_on_resize_mode_changed)

        # Connect W/H/Scale signals
        self._spin_resize_w.valueChanged.connect(self._on_resize_w_changed)
        self._spin_resize_h.valueChanged.connect(self._on_resize_h_changed)
        self._spin_scale.valueChanged.connect(self._on_resize_scale_changed)

        # Apply Resize button
        self._btn_apply_resize = QPushButton(self._get_icon("image-crop.png"), tr("Apply Resize"))
        self._btn_apply_resize.setIconSize(ICON_SZ)
        self._btn_apply_resize.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._btn_apply_resize.clicked.connect(self._apply_resize)
        resize_group_layout.addWidget(self._btn_apply_resize)

        layout.addWidget(resize_group)

        # Rotate row
        rot_layout = QVBoxLayout()
        rot_layout.setSpacing(space("xs"))

        # Straighten slider
        fine_rot_header = QHBoxLayout()
        self._lbl_fine_rot = QLabel(f"{tr('Straighten:')} 0°")
        self._lbl_fine_rot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._btn_reset_rot = QPushButton(tr("Reset"))
        self._btn_reset_rot.setFixedHeight(24)
        self._btn_reset_rot.setStyleSheet(f"padding: 2px 8px; font-size: {font_px('footnote')}px;")
        fine_rot_header.addWidget(self._lbl_fine_rot, stretch=1)
        fine_rot_header.addWidget(self._btn_reset_rot)
        rot_layout.addLayout(fine_rot_header)
        btn_reset_rot = self._btn_reset_rot

        self._slider_fine_rot = QSlider(Qt.Orientation.Horizontal)
        self._slider_fine_rot.setRange(-45, 45)
        self._slider_fine_rot.setValue(0)
        rot_layout.addWidget(self._slider_fine_rot)

        def _on_fine_rot_changed(angle: int):
            self._lbl_fine_rot.setText(f"{tr('Straighten:')} {angle}°")
            if self.current_image.isNull():
                return
            if self._fine_rot_base_image is None or self._fine_rot_base_image.isNull():
                self._push_undo("Straighten", bake=True)
                self._straighten_index = self._undo_stack.index()
                self._fine_rot_base_image = self.current_image.copy()

            if angle == 0:
                self.current_image = self._fine_rot_base_image.copy()
            else:
                transform = QTransform().rotate(angle)
                self.current_image = self._fine_rot_base_image.transformed(transform, Qt.TransformationMode.SmoothTransformation)
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

        def _on_reset_fine_rot():
            if self._fine_rot_base_image is not None and not self._fine_rot_base_image.isNull():
                if self._straighten_index is not None and self._undo_stack.index() == self._straighten_index:
                    # Drop the straighten step itself so Reset leaves no phantom change.
                    self._undo_stack.undo()
                else:
                    self.current_image = self._fine_rot_base_image.copy()
                    self.canvas.set_image(self.current_image)
                    self._update_image_info_label()
            self._straighten_index = None
            self._fine_rot_base_image = None
            self._slider_fine_rot.blockSignals(True)
            self._slider_fine_rot.setValue(0)
            self._lbl_fine_rot.setText(f"{tr('Straighten:')} 0°")
            self._slider_fine_rot.blockSignals(False)

        self._slider_fine_rot.valueChanged.connect(_on_fine_rot_changed)
        btn_reset_rot.clicked.connect(_on_reset_fine_rot)

        self._btn_rot_ccw = _btn("object-rotate-left.png",  tr("Rotate Left"))
        self._btn_rot_cw  = _btn("object-rotate-right.png", tr("Rotate Right"))
        rot_layout.addWidget(self._btn_rot_ccw)
        rot_layout.addWidget(self._btn_rot_cw)
        layout.addLayout(rot_layout)
        btn_rot_ccw = self._btn_rot_ccw
        btn_rot_cw = self._btn_rot_cw

        # Flip row
        flip_layout = QVBoxLayout()
        flip_layout.setSpacing(space("xs"))
        self._btn_flip_h = _btn("object-flip-horizontal.png", tr("Flip Horizontal"))
        self._btn_flip_v = _btn("object-flip-horizontal.png", tr("Flip Vertical"))
        # There is no vertical flip icon: show the horizontal one turned 90°.
        flip_pixmap = self._btn_flip_v.icon().pixmap(ICON_SZ * 2)
        if not flip_pixmap.isNull():
            self._btn_flip_v.setIcon(QIcon(flip_pixmap.transformed(QTransform().rotate(90))))
        flip_layout.addWidget(self._btn_flip_h)
        flip_layout.addWidget(self._btn_flip_v)
        layout.addLayout(flip_layout)
        btn_flip_h = self._btn_flip_h
        btn_flip_v = self._btn_flip_v

        layout.addStretch()

        btn_start_crop.toggled.connect(self.canvas.set_crop_mode)
        btn_apply_crop.clicked.connect(self._apply_crop)
        btn_rot_ccw.clicked.connect(lambda: self._rotate_image(-90))
        btn_rot_cw.clicked.connect(lambda: self._rotate_image(90))
        btn_flip_h.clicked.connect(lambda: self._flip_image(True, False))
        btn_flip_v.clicked.connect(lambda: self._flip_image(False, True))

        # Save row
        action_layout = QVBoxLayout()
        action_layout.setSpacing(space("xs"))
        self._btn_crop_overwrite = _btn("document-save.png",    tr("Overwrite"))
        self._btn_crop_save_as   = _btn("document-save-as.png", tr("Save As"))
        self._btn_crop_overwrite.clicked.connect(self._save_overwrite)
        self._btn_crop_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(self._btn_crop_overwrite)
        action_layout.addWidget(self._btn_crop_save_as)
        layout.addLayout(action_layout)

        return panel


    def _create_annotation_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        # ── Title ──────────────────────────────────────────────
        self._lbl_anno_title = QLabel(tr("Annotations & Mosaic"))
        self._lbl_anno_title.setWordWrap(True)
        self._lbl_anno_title.setStyleSheet(f"font-weight: bold; font-size: {font_px('callout')}px; margin-bottom: 4px;")
        layout.addWidget(self._lbl_anno_title)

        # ── Undo / Redo row ────────────────────────────────────
        ur_layout = QHBoxLayout()
        ur_layout.setSpacing(space("xs"))
        self._btn_undo = QPushButton(self._get_icon("edit-undo.png"), tr("Undo"))
        self._btn_redo = QPushButton(self._get_icon("edit-redo.png"), tr("Redo"))
        self._btn_undo.setIconSize(QSize(16, 16))
        self._btn_redo.setIconSize(QSize(16, 16))
        self._btn_undo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._btn_redo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._btn_undo.clicked.connect(self._undo)
        self._btn_redo.clicked.connect(self._redo)
        ur_layout.addWidget(self._btn_undo)
        ur_layout.addWidget(self._btn_redo)
        layout.addLayout(ur_layout)

        # ── Tool buttons (2×3 grid) ────────────────────
        from PySide6.QtWidgets import QGridLayout
        tools_layout = QGridLayout()
        tools_layout.setSpacing(space("xs"))

        def _tb(icon: str, label: str) -> QPushButton:
            b = QPushButton(self._get_icon(icon), label)
            b.setCheckable(True)
            b.setIconSize(QSize(18, 18))
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            return b

        self._btn_rect   = _tb("draw-rectangle.png",   tr("Rectangle"))
        self._btn_arrow  = _tb("go-next.png",           tr("Arrow"))
        self._btn_free   = _tb("draw-freehand.png",     tr("Freehand"))
        self._btn_mosaic = _tb("cm_thumbnailsview.png", tr("Mosaic"))
        self._btn_text   = _tb("cm_edit.png",           tr("Text"))

        btn_rect = self._btn_rect
        btn_arrow = self._btn_arrow
        btn_free = self._btn_free
        btn_mosaic = self._btn_mosaic
        btn_text = self._btn_text

        tools_layout.addWidget(btn_rect,   0, 0)
        tools_layout.addWidget(btn_arrow,  0, 1)
        tools_layout.addWidget(btn_free,   1, 0)
        tools_layout.addWidget(btn_mosaic, 1, 1)
        tools_layout.addWidget(btn_text,   2, 0, 1, 2)
        layout.addLayout(tools_layout)

        all_btns = [btn_rect, btn_arrow, btn_free, btn_mosaic, btn_text]
        btn_rect.toggled.connect(  lambda c: self._toggle_tool(ToolType.RECTANGLE, c, [b for b in all_btns if b is not btn_rect]))
        btn_arrow.toggled.connect( lambda c: self._toggle_tool(ToolType.ARROW,     c, [b for b in all_btns if b is not btn_arrow]))
        btn_free.toggled.connect(  lambda c: self._toggle_tool(ToolType.FREEHAND,  c, [b for b in all_btns if b is not btn_free]))
        btn_mosaic.toggled.connect(lambda c: self._toggle_tool(ToolType.MOSAIC,    c, [b for b in all_btns if b is not btn_mosaic]))
        btn_text.toggled.connect(  lambda c: self._toggle_tool(ToolType.TEXT,      c, [b for b in all_btns if b is not btn_text]))

        # ── Color row ──────────────────────────────────────────
        self._lbl_color = QLabel(tr("Color:"))
        layout.addWidget(self._lbl_color)

        color_layout = QHBoxLayout()
        color_layout.setSpacing(space("xxs"))

        # Current-color indicator square
        self._color_indicator = QPushButton()
        self._color_indicator.setFixedSize(22, 22)
        self._color_indicator.setToolTip(tr("Current color"))
        self._color_indicator.setStyleSheet("background-color: red; border: 1px solid #aaa; border-radius: 2px;")

        def _preset(hex_color: str):
            btn = QPushButton()
            btn.setFixedSize(22, 22)
            btn.setStyleSheet(f"background-color: {hex_color}; border: 1px solid #aaa; border-radius: 2px;")
            btn.setToolTip(hex_color)
            btn.clicked.connect(lambda: self._set_color(QColor(hex_color)))
            return btn

        self._btn_custom_color = QPushButton(tr("..."))
        self._btn_custom_color.setFixedSize(28, 22)
        self._btn_custom_color.setToolTip(tr("Custom color"))
        self._btn_custom_color.clicked.connect(self._pick_color)
        btn_custom = self._btn_custom_color

        color_layout.addWidget(self._color_indicator)
        color_layout.addWidget(_preset("#FF0000"))
        color_layout.addWidget(_preset("#0078D7"))
        color_layout.addWidget(_preset("#000000"))
        color_layout.addWidget(_preset("#FFFF00"))
        color_layout.addWidget(btn_custom)
        color_layout.addStretch()
        layout.addLayout(color_layout)

        # ── Width slider ───────────────────────────────────────
        width_layout = QHBoxLayout()
        width_layout.setSpacing(space("sm"))
        self._lbl_width = QLabel(tr("Width:"))
        width_layout.addWidget(self._lbl_width)
        self._width_slider = QSlider(Qt.Orientation.Horizontal)
        self._width_slider.setRange(1, 20)
        self._width_slider.setValue(self.canvas.anno_width)
        self._width_label = QLabel(str(self.canvas.anno_width))
        self._width_label.setFixedWidth(24)
        self._width_slider.valueChanged.connect(self._on_width_changed)
        width_layout.addWidget(self._width_slider)
        width_layout.addWidget(self._width_label)
        layout.addLayout(width_layout)

        # ── Font controls (Text Tool) ──────────────────────────
        from PySide6.QtWidgets import QCompleter, QFontComboBox, QSpinBox

        font_family_layout = QHBoxLayout()
        font_family_layout.setSpacing(space("sm"))
        self._lbl_font = QLabel(tr("Font:"))
        font_family_layout.addWidget(self._lbl_font)

        self._font_combo = QFontComboBox()
        self._font_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._font_combo.setMinimumContentsLength(10)
        self._font_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._font_combo.setCurrentFont(QFont(self.canvas.anno_font_family))
        completer = self._font_combo.completer()
        if completer:
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._font_combo.currentFontChanged.connect(self._on_font_family_changed)
        font_family_layout.addWidget(self._font_combo, stretch=1)
        layout.addLayout(font_family_layout)

        font_size_layout = QHBoxLayout()
        font_size_layout.setSpacing(space("sm"))
        self._lbl_size = QLabel(tr("Size:"))
        font_size_layout.addWidget(self._lbl_size)
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 144)
        self._font_size_spin.setValue(self.canvas.anno_font_size)
        self._font_size_spin.setFixedWidth(64)
        self._font_size_spin.valueChanged.connect(self._on_font_size_changed)
        font_size_layout.addWidget(self._font_size_spin)
        font_size_layout.addStretch()
        layout.addLayout(font_size_layout)

        # ── Annotation list (collapsible) ──────────────────────
        self._anno_group = QGroupBox(safe_tr("Annotations (%d)", 0))
        self._anno_group.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._anno_group.setCheckable(True)
        self._anno_group.setChecked(False)
        self._anno_group.setFlat(True)
        anno_group_layout = QVBoxLayout(self._anno_group)
        anno_group_layout.setContentsMargins(*insets("none", "xs", "none", "none"))

        self._anno_list = QListWidget()
        self._anno_list.setMaximumHeight(120)
        self._anno_list.setAlternatingRowColors(True)
        self._anno_list.currentRowChanged.connect(self._on_anno_list_row_changed)
        self._anno_list.itemSelectionChanged.connect(self._on_anno_list_selection_changed)
        anno_group_layout.addWidget(self._anno_list)

        self._btn_delete_anno = QPushButton(self._get_icon("edit-delete.png"), tr("Delete Selected"))
        self._btn_delete_anno.setIconSize(QSize(16, 16))
        self._btn_delete_anno.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._btn_delete_anno.clicked.connect(self._delete_selected_annotation)
        anno_group_layout.addWidget(self._btn_delete_anno)
        layout.addWidget(self._anno_group)

        layout.addStretch()

        # ── Save row ───────────────────────────────────────────
        action_layout = QVBoxLayout()
        action_layout.setSpacing(space("xs"))
        self._btn_anno_overwrite = QPushButton(self._get_icon("document-save.png"),    tr("Overwrite"))
        self._btn_anno_save_as   = QPushButton(self._get_icon("document-save-as.png"), tr("Save As"))
        self._btn_anno_overwrite.setIconSize(QSize(16, 16))
        self._btn_anno_save_as.setIconSize(QSize(16, 16))
        self._btn_anno_overwrite.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._btn_anno_save_as.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._btn_anno_overwrite.clicked.connect(self._save_overwrite)
        self._btn_anno_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(self._btn_anno_overwrite)
        action_layout.addWidget(self._btn_anno_save_as)
        layout.addLayout(action_layout)

        return panel


    def _toggle_tool(self, tool: ToolType, checked: bool, other_btns: list[QPushButton]):
        if checked:
            self.canvas.set_tool(tool)
            for b in other_btns:
                b.setChecked(False)
        else:
            if self.canvas.current_tool == tool:
                self.canvas.set_tool(ToolType.NONE)

    # ── Color helpers ──────────────────────────────────────────────────────────

    def _update_selected_items(self, apply_fn, text: str = "") -> None:
        if not hasattr(self.canvas, "scene"):
            return
        items = [i for i in self.canvas.scene.selectedItems() if self._is_annotation_item(i)]
        if not items:
            return
        before = [_style_snapshot(i) for i in items]
        for item in items:
            apply_fn(item)
        after = [_style_snapshot(i) for i in items]
        if after != before:
            self._undo_stack.push(_StyleCommand(items, before, after, text or "Change style"))

    def _set_color(self, color: QColor) -> None:
        self.canvas.anno_color = color
        self._color_indicator.setStyleSheet(
            f"background-color: {color.name()}; border: 1px solid #aaa; border-radius: 2px;"
        )
        from PySide6.QtGui import QTextCursor
        def apply_color(item):
            if isinstance(item, QGraphicsTextItem):
                item.setDefaultTextColor(color)
                cursor = item.textCursor()
                cursor.select(QTextCursor.SelectionType.Document)
                fmt = cursor.charFormat()
                fmt.setForeground(color)
                cursor.mergeCharFormat(fmt)
                item.setTextCursor(cursor)
            elif hasattr(item, "setPen"):
                pen = item.pen()
                pen.setColor(color)
                item.setPen(pen)
        self._update_selected_items(apply_color, "Change color")

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(self.canvas.anno_color, self, tr("Choose Color"))
        if color.isValid():
            self._set_color(color)

    def _on_width_changed(self, value: int) -> None:
        self.canvas.anno_width = value
        self._width_label.setText(str(value))
        def apply_width(item):
            if hasattr(item, "setPen") and not isinstance(item, QGraphicsTextItem):
                pen = item.pen()
                pen.setWidth(value)
                item.setPen(pen)
        self._update_selected_items(apply_width, "Change line width")

    def _on_font_family_changed(self, font: QFont) -> None:
        self.canvas.anno_font_family = font.family()
        from PySide6.QtGui import QTextCursor
        def apply_font(item):
            if isinstance(item, QGraphicsTextItem):
                f = item.font()
                f.setFamily(font.family())
                item.setFont(f)
                cursor = item.textCursor()
                cursor.select(QTextCursor.SelectionType.Document)
                fmt = cursor.charFormat()
                fmt.setFontFamily(font.family())
                cursor.mergeCharFormat(fmt)
                item.setTextCursor(cursor)
        self._update_selected_items(apply_font, "Change font")

    def _on_font_size_changed(self, value: int) -> None:
        self.canvas.anno_font_size = value
        from PySide6.QtGui import QTextCursor
        def apply_size(item):
            if isinstance(item, QGraphicsTextItem):
                f = item.font()
                f.setPointSize(value)
                item.setFont(f)
                cursor = item.textCursor()
                cursor.select(QTextCursor.SelectionType.Document)
                fmt = cursor.charFormat()
                fmt.setFontPointSize(value)
                cursor.mergeCharFormat(fmt)
                item.setTextCursor(cursor)
        self._update_selected_items(apply_size, "Change font size")

    # ── Annotation list management & bidirectional selection sync ──────────────

    def _refresh_annotation_list(self) -> None:
        """Rebuild the annotation list widget from ``self._annotations``."""
        if not hasattr(self, "_anno_list"):
            return
        self._syncing_anno_selection = True
        try:
            self._anno_list.clear()
            selected_row = -1
            for row, (item, label) in enumerate(self._annotations):
                list_item = QListWidgetItem(label)
                list_item.setData(Qt.ItemDataRole.UserRole, id(item))
                self._anno_list.addItem(list_item)
                if isinstance(item, QGraphicsItem) and item.isSelected():
                    list_item.setSelected(True)
                    if selected_row < 0:
                        selected_row = row
            if selected_row >= 0:
                self._anno_list.setCurrentRow(selected_row)
            self._anno_group.setTitle(safe_tr("Annotations (%d)", len(self._annotations)))
        finally:
            self._syncing_anno_selection = False

    def _on_annotation_added(self, item: object, tool: ToolType, label: str) -> None:
        """Called when canvas emits annotation_added (the item is already in the scene)."""
        self._undo_stack.push(_AnnotationCommand(self, item, label, add=True))

    def _on_annotation_geometry_changed(self, item: object, before: tuple, after: tuple) -> None:
        """Push an undoable geometry command when an annotation finishes moving or resizing."""
        self._undo_stack.push(AnnotationGeometryCommand(item, before, after, "Transform annotation"))
        self._sync_annotation_controls_from_item(item)

    def _sync_annotation_controls_from_item(self, item: object) -> None:
        """Populate color/width/font controls from the selected annotation without pushing undo."""
        style = extract_item_style(item)
        col = style.get("color")
        if isinstance(col, QColor) and col.isValid():
            self.canvas.anno_color = QColor(col)
            if hasattr(self, "_color_indicator"):
                self._color_indicator.setStyleSheet(
                    f"background-color: {col.name()}; border: 1px solid #aaa; border-radius: 2px;"
                )
        width = style.get("width")
        if isinstance(width, int) and hasattr(self, "_width_slider"):
            self.canvas.anno_width = width
            self._width_slider.blockSignals(True)
            self._width_slider.setValue(max(self._width_slider.minimum(), min(self._width_slider.maximum(), width)))
            self._width_slider.blockSignals(False)
            if hasattr(self, "_width_label"):
                self._width_label.setText(str(self._width_slider.value()))
        family = style.get("font_family")
        if isinstance(family, str) and family and hasattr(self, "_font_combo"):
            self.canvas.anno_font_family = family
            self._font_combo.blockSignals(True)
            self._font_combo.setCurrentFont(QFont(family))
            self._font_combo.blockSignals(False)
        size = style.get("font_size")
        if isinstance(size, int) and hasattr(self, "_font_size_spin"):
            self.canvas.anno_font_size = size
            self._font_size_spin.blockSignals(True)
            self._font_size_spin.setValue(
                max(self._font_size_spin.minimum(), min(self._font_size_spin.maximum(), size))
            )
            self._font_size_spin.blockSignals(False)

    def _on_canvas_selection_changed(self) -> None:
        """Sync canvas selection -> annotation list widget and populate style controls."""
        if self._syncing_anno_selection or not hasattr(self, "_anno_list"):
            return
        self._syncing_anno_selection = True
        try:
            selected_ids = {
                id(item) for item in self.canvas.scene.selectedItems()
                if self._is_annotation_item(item)
            }
            first_row = -1
            primary_item: object | None = None
            for row, (item, _label) in enumerate(self._annotations):
                list_item = self._anno_list.item(row)
                is_sel = id(item) in selected_ids
                if list_item is not None:
                    list_item.setSelected(is_sel)
                if is_sel and first_row < 0:
                    first_row = row
                    primary_item = item
            if first_row >= 0:
                self._anno_list.setCurrentRow(first_row)
            else:
                self._anno_list.setCurrentRow(-1)
            if primary_item is not None:
                self._sync_annotation_controls_from_item(primary_item)
        finally:
            self._syncing_anno_selection = False

    def _on_anno_list_row_changed(self, row: int) -> None:
        """Sync single current-row change in annotation list -> canvas selection."""
        if self._syncing_anno_selection:
            return
        self._sync_canvas_selection_from_list(preferred_row=row)

    def _on_anno_list_selection_changed(self) -> None:
        """Sync annotation list selection -> canvas selection."""
        if self._syncing_anno_selection:
            return
        self._sync_canvas_selection_from_list()

    def _sync_canvas_selection_from_list(self, preferred_row: int | None = None) -> None:
        if not hasattr(self, "_anno_list"):
            return
        self._syncing_anno_selection = True
        try:
            rows = [self._anno_list.row(li) for li in self._anno_list.selectedItems()]
            if not rows and preferred_row is not None and 0 <= preferred_row < len(self._annotations):
                rows = [preferred_row]
            self.canvas.scene.clearSelection()
            primary_item: object | None = None
            for row in rows:
                if 0 <= row < len(self._annotations):
                    item_obj = self._annotations[row][0]
                    if isinstance(item_obj, QGraphicsItem):
                        if not (item_obj.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable):
                            item_obj.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
                        item_obj.setSelected(True)
                    if primary_item is None:
                        primary_item = item_obj
            if primary_item is not None:
                self._sync_annotation_controls_from_item(primary_item)
        finally:
            self._syncing_anno_selection = False

    def _delete_selected_annotation(self) -> None:
        # Prefer selected annotation items on canvas; fall back to list current row.
        selected_ids = {
            id(i) for i in self.canvas.scene.selectedItems()
            if self._is_annotation_item(i)
        }
        targets = [(item_obj, label) for item_obj, label in self._annotations if id(item_obj) in selected_ids]
        if not targets:
            row = self._anno_list.currentRow()
            if 0 <= row < len(self._annotations):
                targets = [self._annotations[row]]
        if not targets:
            return
        if len(targets) == 1:
            item_obj, label = targets[0]
            self._undo_stack.push(_AnnotationCommand(self, item_obj, label, add=False))
        else:
            self._undo_stack.beginMacro("Delete annotations")
            for item_obj, label in targets:
                self._undo_stack.push(_AnnotationCommand(self, item_obj, label, add=False))
            self._undo_stack.endMacro()

    # ── Color & Tone non-destructive preview / apply / before-after ───────────

    def _on_color_adjustments_changed(self, adj: ColorAdjustments) -> None:
        self._pending_color_adj = adj
        self._color_comparing_before = False
        if self.current_image.isNull():
            return
        # Synchronous for <= 1 MP images (instant feedback & deterministic tests); debounced for huge images.
        if self.current_image.width() * self.current_image.height() <= 1_000_000:
            self._color_preview_timer.stop()
            self._render_color_preview()
        else:
            self._color_preview_timer.start()

    def _render_color_preview(self) -> None:
        if self.current_image.isNull():
            return
        if self._color_comparing_before:
            self._show_before_image()
            return
        if self._pending_color_adj.is_identity():
            self.canvas.set_preview_image(self.current_image)
            return
        preview = apply_color_adjustments(self.current_image, self._pending_color_adj)
        self.canvas.set_preview_image(preview)

    def _show_before_image(self) -> None:
        if self.current_image.isNull():
            return
        if not self._pending_color_adj.is_identity():
            # Compare against unadjusted pre-slider image
            self.canvas.set_preview_image(self.current_image)
        elif not self._original_image.isNull():
            # Compare against originally opened image
            self.canvas.set_preview_image(self._original_image)
        else:
            self.canvas.set_preview_image(self.current_image)

    def _on_before_after_toggled(self, show_before: bool) -> None:
        self._color_comparing_before = show_before
        if show_before:
            self._show_before_image()
        else:
            self._render_color_preview()

    def _on_color_apply_requested(self, adj: ColorAdjustments) -> None:
        if self.current_image.isNull() or adj.is_identity():
            return
        self._color_preview_timer.stop()
        adjusted = apply_color_adjustments(self.current_image, adj)
        self._pending_color_adj = ColorAdjustments()
        self._color_comparing_before = False
        self.panel_color.reset_controls()
        self._push_undo("Color & Tone")
        self._show_image(adjusted)

    def _on_color_reset_requested(self) -> None:
        self._color_preview_timer.stop()
        self._pending_color_adj = ColorAdjustments()
        self._color_comparing_before = False
        if not self.current_image.isNull():
            self.canvas.set_preview_image(self.current_image)

    def _reset_color_preview_if_needed(self) -> None:
        self._color_preview_timer.stop()
        had_preview = (not self._pending_color_adj.is_identity()) or self._color_comparing_before
        self._pending_color_adj = ColorAdjustments()
        self._color_comparing_before = False
        if hasattr(self, "panel_color"):
            self.panel_color.reset_controls()
        if had_preview and not self.current_image.isNull():
            self.canvas.set_preview_image(self.current_image)

    # ── Export & EXIF Inspector dialogs ───────────────────────────────────────

    def _open_export_dialog(self) -> bool:
        if self.current_image.isNull():
            return False
        self._clear_active_crop_tool()
        self._reset_color_preview_if_needed()
        rendered = self._render_annotated_image()
        dlg = ImageExportDialog(rendered, source_filepath=self.filepath, parent=self)
        if dlg.exec() == ImageExportDialog.DialogCode.Accepted and dlg.exported_path:
            self.file_saved.emit(dlg.exported_path)
            return True
        return False

    def _open_exif_inspector(self) -> None:
        dlg = ExifInspectorDialog(
            self.filepath,
            image=self.current_image if not self.current_image.isNull() else None,
            parent=self,
        )
        dlg.exec()

    # ── Undo / Redo ────────────────────────────────────────────────────────────

    def _push_undo(self, text: str = "", bake: bool = False) -> None:
        """Record the current image before a pixel change the caller makes next.

        *text* names the step internally (no undo menu shows it, so it is not translated).

        *bake* first flattens annotations and the watermark into the pixels, as
        transforms (crop, resize, rotate, flip, straighten) would misplace them.
        """
        if self.current_image.isNull():
            return
        if self._original_image.isNull():
            self._original_image = self.current_image.copy()
        label = text or "Edit image"
        has_overlay = bool(self._annotations) or (
            hasattr(self.canvas, "watermark_item") and self.canvas.watermark_item.isVisible()
        )
        if bake and has_overlay:
            self._undo_stack.beginMacro(label)
            self._undo_stack.push(_BakeCommand(self))
            self._undo_stack.push(_ImageChangeCommand(self, self.current_image, label))
            self._undo_stack.endMacro()
        else:
            self._undo_stack.push(_ImageChangeCommand(self, self.current_image, label))

    def _show_image(self, image: QImage) -> None:
        self.current_image = image
        self._reset_fine_rot_ui()
        self._color_preview_timer.stop()
        self._pending_color_adj = ColorAdjustments()
        self._color_comparing_before = False
        if hasattr(self, "panel_color"):
            self.panel_color.reset_controls()
        self.canvas.set_image(image)
        self._update_image_info_label()

    def _undo(self) -> None:
        """Undo the most recent edit of any kind."""
        self._undo_stack.undo()

    def _redo(self) -> None:
        """Redo the most recently undone edit."""
        self._undo_stack.redo()

    def _apply_mosaic(self, rect: QRect) -> None:
        if not self.current_image.isNull() and rect.width() > 0 and rect.height() > 0:
            img_rect = rect.intersected(self.current_image.rect())
            if img_rect.width() > 0 and img_rect.height() > 0:
                self._push_undo("Mosaic")
                mosaic_region = self.current_image.copy(img_rect)
                scale_w = max(1, img_rect.width() // 15)
                scale_h = max(1, img_rect.height() // 15)
                mosaic_region = mosaic_region.scaled(scale_w, scale_h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
                mosaic_region = mosaic_region.scaled(img_rect.width(), img_rect.height(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)

                painter = QPainter(self.current_image)
                painter.drawImage(img_rect.topLeft(), mosaic_region)
                painter.end()
                self._reset_fine_rot_ui()
                self.canvas.set_image(self.current_image)

    def _is_annotation_item(self, item: object) -> bool:
        if is_annotation_handle(item) or isinstance(item, CropOverlayItem):
            return False
        return item not in (
            self.canvas.pixmap_item,
            self.canvas._guide_h,
            self.canvas._guide_v,
            getattr(self.canvas, 'watermark_item', None),
            getattr(self.canvas, 'current_item', None),
        )

    def _render_annotated_image(self) -> QImage:
        """Return a copy of the image with annotations/watermark rendered in.

        Does not modify the editor: annotations stay editable until the caller
        commits the result (see ``_commit_baked_image``). Selection outlines,
        resize handles, and transient crop overlays are hidden during baking.
        """
        self.canvas.scene._disable_bg = True
        temp_item = getattr(self.canvas, 'current_item', None)
        temp_was_visible = temp_item.isVisible() if temp_item is not None else False
        if temp_item is not None:
            temp_item.setVisible(False)
        selected_items = list(self.canvas.scene.selectedItems())
        self._syncing_anno_selection = True
        self.canvas.scene.clearSelection()
        img = self.current_image.copy()
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        try:
            target_rect = QRectF(img.rect())
            source_rect = self.canvas.pixmap_item.sceneBoundingRect()
            self.canvas.scene.render(painter, target_rect, source_rect)
        finally:
            painter.end()
            for sel in selected_items:
                if sel.scene() is self.canvas.scene:
                    sel.setSelected(True)
            self._syncing_anno_selection = False
            if temp_item is not None:
                temp_item.setVisible(temp_was_visible)
            self.canvas.scene._disable_bg = False
        return img

    def _commit_baked_image(self, img: QImage) -> None:
        """Replace the image with *img* and drop the now-baked vector items."""
        self.current_image = img
        for item in self.canvas.scene.items():
            if self._is_annotation_item(item):
                self.canvas.scene.removeItem(item)
        self._annotations.clear()
        if hasattr(self, '_anno_list'):
            self._anno_list.clear()
            self._anno_group.setTitle(safe_tr("Annotations (%d)", 0))
        if hasattr(self.canvas, 'watermark_item'):
            self.canvas.watermark_item.setVisible(False)
        self.canvas.set_image(self.current_image)

    def _bake_annotations(self) -> None:
        """Flatten annotations/watermark into the image immediately."""
        if not self.current_image.isNull():
            self._commit_baked_image(self._render_annotated_image())

    def _write_image(self, image: QImage, path: str) -> bool:
        """Encode *image* by the extension of *path* and save it atomically.

        Reports failures to the user; the existing file is never truncated.
        """
        fmt = os.path.splitext(path)[1].lstrip('.').lower()
        if fmt == "jpeg":
            fmt = "jpg"
        supported = {bytes(f).decode("ascii", "ignore").lower()
                     for f in QImageWriter.supportedImageFormats()}
        if fmt not in supported:
            QMessageBox.critical(
                self, tr("Save Error"),
                safe_tr("Cannot save '%s': unsupported image format.", os.path.basename(path)),
            )
            return False
        if fmt == "jpg" and image.hasAlphaChannel():
            # JPEG has no alpha: Qt would turn transparent pixels black.
            flat = QImage(image.size(), QImage.Format.Format_RGB32)
            flat.fill(QColor(Qt.GlobalColor.white))
            painter = QPainter(flat)
            painter.drawImage(0, 0, image)
            painter.end()
            image = flat
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        # Qt's default JPEG quality (75) visibly degrades photos on overwrite.
        quality = _JPEG_SAVE_QUALITY if fmt == "jpg" else -1
        encoded = image.save(buffer, fmt.upper(), quality)
        buffer.close()
        if not encoded or data.isEmpty():
            QMessageBox.critical(
                self, tr("Save Error"),
                safe_tr("Cannot encode the image as %s.", fmt.upper()),
            )
            return False
        payload = bytes(data)
        if fmt == "jpg":
            payload = self._with_source_jpeg_metadata(payload)
        try:
            atomic_write_bytes(path, payload)
        except OSError as exc:
            QMessageBox.critical(
                self, tr("Save Error"),
                safe_tr("Failed to save file '%s':\n%s", path, str(exc)),
            )
            return False
        return True

    def _with_source_jpeg_metadata(self, encoded: bytes) -> bytes:
        """Copy EXIF/GPS and ICC metadata of the opened JPEG into *encoded*."""
        source = getattr(self, "filepath", "")
        if not source or os.path.splitext(source)[1].lower() not in (".jpg", ".jpeg"):
            return encoded
        try:
            with open(source, "rb") as f:
                original = f.read()
        except OSError as exc:
            _log.warning("Cannot read metadata from %s: %s", source, exc)
            return encoded
        return transplant_metadata(original, encoded)

    def _create_status_bar(self) -> QWidget:
        bar = QWidget(self)
        bar.setObjectName("ImageEditorStatusBar")
        bar.setMinimumHeight(30)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(*insets("md", "none"))
        layout.setSpacing(space("sm"))

        self.lbl_image_info = QLabel()
        layout.addWidget(self.lbl_image_info)
        layout.addStretch()

        def _tool_btn(text: str, tooltip: str, callback, icon_name: str | None = None, min_width: int = 28) -> QPushButton:
            btn = QPushButton()
            btn.setObjectName("ImageEditorStatusBarBtn")
            if icon_name:
                btn.setIcon(self._get_icon(icon_name))
                btn.setIconSize(QSize(14, 14))
            if text:
                btn.setText(text)
            btn.setToolTip(tooltip)
            btn.setMinimumHeight(max(28, btn.fontMetrics().height() + 8))
            btn.setMinimumWidth(min_width)
            btn.clicked.connect(callback)
            return btn

        self._btn_zoom_out = _tool_btn("", tr("Zoom Out"), self.canvas.zoom_out, icon_name="zoom-out.png", min_width=28)
        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(46)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._btn_zoom_in = _tool_btn("", tr("Zoom In"), self.canvas.zoom_in, icon_name="zoom-in.png", min_width=28)
        self._btn_zoom_1_1 = _tool_btn("1:1", tr("Actual Size"), self.canvas.zoom_actual_size, min_width=36)
        self._btn_zoom_fit = _tool_btn("", tr("Fit to Window"), self.canvas.zoom_fit_window, icon_name="view-fullscreen.png", min_width=28)

        layout.addWidget(self._btn_zoom_out)
        layout.addWidget(self.lbl_zoom)
        layout.addWidget(self._btn_zoom_in)
        layout.addWidget(self._btn_zoom_1_1)
        layout.addWidget(self._btn_zoom_fit)

        return bar

    def _update_zoom_label(self, zoom: float):
        if hasattr(self, 'lbl_zoom'):
            pct = int(round(zoom * 100))
            self.lbl_zoom.setText(f"{pct}%")

    def _update_image_info_label(self):
        if hasattr(self, 'lbl_image_info') and not self.current_image.isNull():
            w, h = self.current_image.width(), self.current_image.height()
            ext = os.path.splitext(self.filepath)[1].upper().lstrip('.') if self.filepath else "RAW"
            has_a = tr("RGBA") if self.current_image.hasAlphaChannel() else tr("RGB")
            self.lbl_image_info.setText(f"{w} × {h} px  |  {ext} ({has_a})")

    def _copy_to_clipboard(self) -> None:
        if not self.current_image.isNull():
            QApplication.clipboard().setImage(self._render_annotated_image())

    def _reset_fine_rot_ui(self) -> None:
        self._fine_rot_base_image = None
        if hasattr(self, '_slider_fine_rot'):
            self._slider_fine_rot.blockSignals(True)
            self._slider_fine_rot.setValue(0)
            if hasattr(self, '_lbl_fine_rot'):
                self._lbl_fine_rot.setText(f"{tr('Straighten:')} 0°")
            self._slider_fine_rot.blockSignals(False)

    # ── Image Resizing Logic ───────────────────────────────────────────────────

    def _is_proportional_mode(self) -> bool:
        """Return True when the Proportional radio button is selected."""
        return hasattr(self, '_radio_proportional') and self._radio_proportional.isChecked()

    def _on_resize_w_changed(self, val: int) -> None:
        if self.current_image.isNull():
            return
        if not self._is_proportional_mode():
            # Custom Size: leave H untouched, no scale sync
            return
        orig_w = self.current_image.width()
        orig_h = self.current_image.height()
        if orig_w <= 0:
            return
        aspect = orig_w / max(1, orig_h)
        new_h = max(1, int(round(val / aspect)))
        self._spin_resize_h.blockSignals(True)
        self._spin_resize_h.setValue(new_h)
        self._spin_resize_h.blockSignals(False)
        pct = int(round(val / orig_w * 100))
        self._spin_scale.blockSignals(True)
        self._spin_scale.setValue(pct)
        self._spin_scale.blockSignals(False)

    def _on_resize_h_changed(self, val: int) -> None:
        if self.current_image.isNull():
            return
        if not self._is_proportional_mode():
            # Custom Size: leave W untouched, no scale sync
            return
        orig_w = self.current_image.width()
        orig_h = self.current_image.height()
        if orig_h <= 0:
            return
        aspect = orig_w / max(1, orig_h)
        new_w = max(1, int(round(val * aspect)))
        self._spin_resize_w.blockSignals(True)
        self._spin_resize_w.setValue(new_w)
        self._spin_resize_w.blockSignals(False)
        pct = int(round(val / orig_h * 100))
        self._spin_scale.blockSignals(True)
        self._spin_scale.setValue(pct)
        self._spin_scale.blockSignals(False)

    def _on_resize_scale_changed(self, pct: int) -> None:
        """Only active in Proportional mode; ignored otherwise (widget is disabled)."""
        if self.current_image.isNull():
            return
        if not self._is_proportional_mode():
            return
        new_w = max(1, int(round(self.current_image.width() * pct / 100.0)))
        new_h = max(1, int(round(self.current_image.height() * pct / 100.0)))
        self._spin_resize_w.blockSignals(True)
        self._spin_resize_h.blockSignals(True)
        self._spin_resize_w.setValue(new_w)
        self._spin_resize_h.setValue(new_h)
        self._spin_resize_w.blockSignals(False)
        self._spin_resize_h.blockSignals(False)

    def _on_resize_preset(self, pct: int) -> None:
        if hasattr(self, '_spin_scale'):
            self._spin_scale.setValue(pct)

    def _sync_resize_inputs(self) -> None:
        if hasattr(self, '_spin_resize_w') and not self.current_image.isNull():
            w, h = self.current_image.width(), self.current_image.height()
            self._spin_resize_w.blockSignals(True)
            self._spin_resize_h.blockSignals(True)
            self._spin_scale.blockSignals(True)
            self._spin_resize_w.setValue(w)
            self._spin_resize_h.setValue(h)
            self._spin_scale.setValue(100)
            self._spin_resize_w.blockSignals(False)
            self._spin_resize_h.blockSignals(False)
            self._spin_scale.blockSignals(False)

    def _apply_resize(self) -> None:
        if self.current_image.isNull() or not hasattr(self, '_spin_resize_w'):
            return
        target_w = self._spin_resize_w.value()
        target_h = self._spin_resize_h.value()
        if target_w <= 0 or target_h <= 0:
            return
        if target_w == self.current_image.width() and target_h == self.current_image.height():
            return

        self._push_undo("Resize", bake=True)
        self.current_image = self.current_image.scaled(
            target_w, target_h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        self._reset_fine_rot_ui()
        self.canvas.set_image(self.current_image)
        self._update_image_info_label()
        self._sync_resize_inputs()

    def _on_image_loaded_callback(self, img: QImage):
        if self._closing:
            return
        self.current_image = img
        self._original_image = img.copy()
        self._reset_fine_rot_ui()
        self._reset_color_preview_if_needed()
        self._update_image_info_label()
        # canvas.set_image() ran before current_image was set, so sync again now.
        self._sync_resize_inputs()
        self._undo_stack.clear()
        self._undo_stack.setUndoLimit(_undo_limit_for(img))
        self.canvas.zoom_fit_window()

    def _apply_crop(self) -> None:
        if self.canvas.current_item and not self.current_image.isNull():
            # current_item is the crop rect item when in CROP mode
            scene_rect = self.canvas.current_item.rect()
            img_rect = scene_rect.toRect().intersected(self.current_image.rect())
            if img_rect.width() > 0 and img_rect.height() > 0:
                self._push_undo("Crop", bake=True)
                self.current_image = self.current_image.copy(img_rect)
                self._reset_fine_rot_ui()
                if hasattr(self, '_btn_start_crop') and self._btn_start_crop.isChecked():
                    self._btn_start_crop.blockSignals(True)
                    self._btn_start_crop.setChecked(False)
                    self._btn_start_crop.blockSignals(False)
                self.canvas.set_crop_mode(False)
                self.canvas.set_image(self.current_image)
                self._update_image_info_label()

    def _rotate_image(self, angle: int) -> None:
        if not self.current_image.isNull():
            self._push_undo("Rotate", bake=True)
            transform = QTransform().rotate(angle)
            self.current_image = self.current_image.transformed(transform, Qt.TransformationMode.SmoothTransformation)
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

    def _flip_image(self, horizontal: bool, vertical: bool) -> None:
        if not self.current_image.isNull():
            self._push_undo("Flip", bake=True)
            if hasattr(QImage, "flipped"):  # Qt 6.9+; mirrored() is deprecated there
                orientations = Qt.Orientation(0)
                if horizontal:
                    orientations |= Qt.Orientation.Horizontal
                if vertical:
                    orientations |= Qt.Orientation.Vertical
                self.current_image = self.current_image.flipped(orientations)
            else:
                self.current_image = self.current_image.mirrored(horizontal, vertical)
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

    def mark_unsaved(self) -> None:
        """Treat the image as unsaved (e.g. its upload back to a network VFS failed)."""
        self._force_unsaved = True

    def _is_modified(self) -> bool:
        """Check if any destructive changes or vector annotations have been added."""
        if not self.current_image or self.current_image.isNull():
            return False
        if getattr(self, "_force_unsaved", False):
            return True
        return not self._undo_stack.isClean()

    def _clear_active_crop_tool(self) -> None:
        if hasattr(self, '_btn_start_crop') and self._btn_start_crop.isChecked():
            self._btn_start_crop.blockSignals(True)
            self._btn_start_crop.setChecked(False)
            self._btn_start_crop.blockSignals(False)
        if self.canvas.current_tool == ToolType.CROP:
            self.canvas.set_tool(ToolType.NONE)
        else:
            self.canvas.clear_temp_item()

    def _save_overwrite(self, confirm: bool = True) -> bool:
        """Save over the original file.

        *confirm* asks before replacing an existing file; the close dialog's
        "Save" button already is that confirmation, so it passes False.
        """
        if self.current_image.isNull():
            return False
        if not self.filepath:
            return self._save_as()
        if confirm and os.path.exists(self.filepath):
            answer = QMessageBox.question(
                self,
                tr("Overwrite Original"),
                safe_tr("Overwrite the original image '%s'?\nThis cannot be undone after saving.",
                        os.path.basename(self.filepath)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return False
        if not self._confirm_flatten_animation(self.filepath):
            return False
        self._clear_active_crop_tool()
        self._reset_color_preview_if_needed()
        baked = self._render_annotated_image()
        if not self._write_image(baked, self.filepath):
            return False
        self._commit_baked_image(baked)
        self._undo_stack.clear()
        self._force_unsaved = False
        self.file_saved.emit(self.filepath)
        return True

    def _confirm_flatten_animation(self, target: str) -> bool:
        """Ask before overwriting an animated GIF, which would keep only the current frame."""
        if os.path.abspath(target) != os.path.abspath(self.filepath) or not target.lower().endswith(".gif"):
            return True
        reader = QImageReader(self.filepath)
        if reader.imageCount() <= 1:
            return True
        answer = QMessageBox.warning(
            self,
            tr("Animated GIF"),
            tr("This GIF is animated. Saving it here keeps only the current frame and loses "
               "the animation.\n\nSave anyway? (Use Save As to keep the original.)"),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Save

    def _save_as(self) -> bool:
        from PySide6.QtWidgets import QFileDialog
        if self.current_image.isNull():
            return False
        # The native dialog already confirms replacing an existing file.
        path, _ = QFileDialog.getSaveFileName(self, tr("Save Image As"), self.filepath)
        if not path or not self._confirm_flatten_animation(path):
            return False
        self._clear_active_crop_tool()
        self._reset_color_preview_if_needed()
        baked = self._render_annotated_image()
        if not self._write_image(baked, path):
            return False
        self._commit_baked_image(baked)
        self.filepath = path
        self.filename = os.path.basename(path)
        self.setWindowTitle(f"{tr('Image Editor')} - {self.filename}")
        self._undo_stack.clear()
        self.file_saved.emit(path)
        self._update_image_info_label()
        return True

    def _disconnect_listeners(self) -> None:
        if callable(getattr(self, '_unsubscribe_i18n', None)):
            try:
                self._unsubscribe_i18n()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                _log.debug("Failed to unsubscribe i18n listener: %s", exc)
            self._unsubscribe_i18n = None
        if getattr(self, '_theme_connected', False):
            safe_disconnect(ThemeManager.instance().theme_changed, self._on_theme_changed)
            self._theme_connected = False

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._clamped_on_show:
            self._clamped_on_show = True
            clamp_window_to_screen(self)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._on_theme_changed()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self._disconnect_listeners()
        return super().event(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Intercept window close to protect against losing unsaved changes."""
        if self._is_modified():
            base = os.path.basename(self.filepath) if self.filepath else tr("Untitled")
            res = QMessageBox.warning(
                self,
                tr("Unsaved Changes"),
                safe_tr("Image '%s' has unsaved changes.\nDo you want to save before closing?", base),
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if res == QMessageBox.StandardButton.Save:
                if not self._save_overwrite(confirm=False):
                    event.ignore()
                    return
            elif res != QMessageBox.StandardButton.Discard:
                event.ignore()
                return

        # Close accepted: only now stop following language/theme changes, so a
        # cancelled close leaves the window fully live-translatable.
        self._closing = True
        save_window_geometry(self, "image_editor")
        self._disconnect_listeners()
        self.closed.emit()
        event.accept()
        self._release_image_buffers()

    def _release_image_buffers(self) -> None:
        """Drop undo snapshots and pixel buffers once a close has been accepted."""
        self._color_preview_timer.stop()
        self._undo_stack.clear()
        self.current_image = QImage()
        self._original_image = QImage()
        self._fine_rot_base_image = None
        canvas = self.canvas
        if canvas.pixmap_item is not None:
            canvas.scene.removeItem(canvas.pixmap_item)
            canvas.pixmap_item = None

    def retranslate_ui(self, lang: str | None = None) -> None:
        """Dynamically retranslate all labels, buttons, tooltips and titles."""
        self.setWindowTitle(tr("Image Editor") + " - " + self.filename)

        # Tool strip tooltips
        if hasattr(self, '_btn_tool_crop'):
            self._btn_tool_crop.setToolTip(tr("Crop"))
        if hasattr(self, '_btn_tool_heal'):
            self._btn_tool_heal.setToolTip(tr("Heal"))
        if hasattr(self, '_btn_tool_annotate'):
            self._btn_tool_annotate.setToolTip(tr("Annotate"))
        if hasattr(self, '_btn_tool_watermark'):
            self._btn_tool_watermark.setToolTip(tr("Watermark"))
        if hasattr(self, '_btn_tool_color'):
            self._btn_tool_color.setToolTip(tr("Color & Tone"))
        if hasattr(self, '_btn_exif_info'):
            self._btn_exif_info.setToolTip(tr("EXIF & Image Metadata"))
        if hasattr(self, '_btn_export_dlg'):
            self._btn_export_dlg.setToolTip(tr("Export…"))
        if hasattr(self, 'panel_color'):
            self.panel_color.retranslate_ui()

        # Crop panel
        if hasattr(self, '_lbl_crop_title'):
            self._lbl_crop_title.setText(tr("Crop & Transform"))
        if hasattr(self, '_lbl_aspect_ratio'):
            self._lbl_aspect_ratio.setText(tr("Aspect Ratio:"))
        if hasattr(self, '_combo_ratio') and self._combo_ratio.count() > 0:
            self._combo_ratio.setItemText(0, tr("Freeform"))
        if hasattr(self, '_btn_start_crop'):
            self._btn_start_crop.setText(tr("Select Area"))
        if hasattr(self, '_btn_apply_crop'):
            self._btn_apply_crop.setText(tr("Apply Crop"))
        if hasattr(self, '_resize_group'):
            self._resize_group.setTitle(tr("Resize Image"))
        if hasattr(self, '_radio_proportional'):
            self._radio_proportional.setText(tr("Proportional"))
        if hasattr(self, '_radio_custom_size'):
            self._radio_custom_size.setText(tr("Custom Size"))
        if hasattr(self, '_lbl_w'):
            self._lbl_w.setText(tr("W:"))
        if hasattr(self, '_lbl_h'):
            self._lbl_h.setText(tr("H:"))
        if hasattr(self, '_lbl_scale'):
            self._lbl_scale.setText(tr("Scale:"))
        if hasattr(self, '_btn_apply_resize'):
            self._btn_apply_resize.setText(tr("Apply Resize"))
        if hasattr(self, '_lbl_fine_rot') and hasattr(self, '_slider_fine_rot'):
            self._lbl_fine_rot.setText(f"{tr('Straighten:')} {self._slider_fine_rot.value()}°")
        if hasattr(self, '_btn_reset_rot'):
            self._btn_reset_rot.setText(tr("Reset"))
        if hasattr(self, '_btn_rot_ccw'):
            self._btn_rot_ccw.setText(tr("Rotate Left"))
        if hasattr(self, '_btn_rot_cw'):
            self._btn_rot_cw.setText(tr("Rotate Right"))
        if hasattr(self, '_btn_flip_h'):
            self._btn_flip_h.setText(tr("Flip Horizontal"))
        if hasattr(self, '_btn_flip_v'):
            self._btn_flip_v.setText(tr("Flip Vertical"))
        if hasattr(self, '_btn_crop_overwrite'):
            self._btn_crop_overwrite.setText(tr("Overwrite"))
        if hasattr(self, '_btn_crop_save_as'):
            self._btn_crop_save_as.setText(tr("Save As"))

        # Heal panel
        if hasattr(self, '_lbl_heal_title'):
            self._lbl_heal_title.setText(tr("Touch-up / Healing"))
        if hasattr(self, '_lbl_intensity') and hasattr(self, '_slider_intensity'):
            self._lbl_intensity.setText(f"{tr('Intensity:')} {self._slider_intensity.value()}%")
        if hasattr(self, '_btn_contrast'):
            self._btn_contrast.setText(tr("Contrast Enhance"))
        if hasattr(self, '_btn_bw'):
            self._btn_bw.setText(tr("B&W Document"))
        if hasattr(self, '_btn_soft'):
            self._btn_soft.setText(tr("Soft Enhance"))
        if hasattr(self, '_btn_beautify'):
            self._btn_beautify.setText(tr("Portrait Beautify"))
        if hasattr(self, '_btn_upscale'):
            self._btn_upscale.setText(tr("2x HD Upscale"))
        if hasattr(self, '_btn_heal_overwrite'):
            self._btn_heal_overwrite.setText(tr("Overwrite"))
        if hasattr(self, '_btn_heal_save_as'):
            self._btn_heal_save_as.setText(tr("Save As"))

        # Annotation panel
        if hasattr(self, '_lbl_anno_title'):
            self._lbl_anno_title.setText(tr("Annotations & Mosaic"))
        if hasattr(self, '_btn_undo'):
            self._btn_undo.setText(tr("Undo"))
        if hasattr(self, '_btn_redo'):
            self._btn_redo.setText(tr("Redo"))
        if hasattr(self, '_btn_rect'):
            self._btn_rect.setText(tr("Rectangle"))
        if hasattr(self, '_btn_arrow'):
            self._btn_arrow.setText(tr("Arrow"))
        if hasattr(self, '_btn_free'):
            self._btn_free.setText(tr("Freehand"))
        if hasattr(self, '_btn_mosaic'):
            self._btn_mosaic.setText(tr("Mosaic"))
        if hasattr(self, '_btn_text'):
            self._btn_text.setText(tr("Text"))
        if hasattr(self, '_lbl_color'):
            self._lbl_color.setText(tr("Color:"))
        if hasattr(self, '_color_indicator'):
            self._color_indicator.setToolTip(tr("Current color"))
        if hasattr(self, '_btn_custom_color'):
            self._btn_custom_color.setToolTip(tr("Custom color"))
        if hasattr(self, '_lbl_width'):
            self._lbl_width.setText(tr("Width:"))
        if hasattr(self, '_lbl_font'):
            self._lbl_font.setText(tr("Font:"))
        if hasattr(self, '_lbl_size'):
            self._lbl_size.setText(tr("Size:"))
        if hasattr(self, '_anno_group'):
            self._anno_group.setTitle(safe_tr("Annotations (%d)", len(self._annotations)))
        if hasattr(self, '_btn_delete_anno'):
            self._btn_delete_anno.setText(tr("Delete Selected"))
        if hasattr(self, '_btn_anno_overwrite'):
            self._btn_anno_overwrite.setText(tr("Overwrite"))
        if hasattr(self, '_btn_anno_save_as'):
            self._btn_anno_save_as.setText(tr("Save As"))

        # Watermark panel
        if hasattr(self, '_lbl_wm_title'):
            self._lbl_wm_title.setText(tr("Watermark"))
        if hasattr(self, '_btn_wm_clear'):
            self._btn_wm_clear.setText(tr("Clear"))
        if hasattr(self, '_btn_mode_add'):
            self._btn_mode_add.setText(tr("Add Watermark"))
        if hasattr(self, '_btn_mode_remove'):
            self._btn_mode_remove.setText(tr("Remove Watermark"))
        if hasattr(self, '_lbl_wm_presets'):
            self._lbl_wm_presets.setText(tr("Presets:"))
        if hasattr(self, '_btn_pre_tiled'):
            self._btn_pre_tiled.setText(tr("Tiled Anti-Copy"))
        if hasattr(self, '_btn_pre_stamp'):
            self._btn_pre_stamp.setText(tr("Confidential Stamp"))
        if hasattr(self, '_btn_pre_banner'):
            self._btn_pre_banner.setText(tr("Audit Banner"))
        if hasattr(self, '_btn_pre_single'):
            self._btn_pre_single.setText(tr("Single Mark"))
        if hasattr(self, '_lbl_wm_type'):
            self._lbl_wm_type.setText(tr("Type:"))
        if hasattr(self, '_combo_wm_type') and self._combo_wm_type.count() >= 2:
            self._combo_wm_type.setItemText(0, tr("Text Watermark"))
            self._combo_wm_type.setItemText(1, tr("Image Watermark"))
        if hasattr(self, '_txt_wm_input'):
            self._txt_wm_input.setPlaceholderText(tr("Enter watermark text..."))
            preset_msgid = getattr(self, '_wm_preset_msgid', None)
            prev_wm_text = getattr(self, '_wm_preset_rendered', None)
            if preset_msgid is not None and self._txt_wm_input.text() == prev_wm_text:
                preset_texts = {
                    "DO NOT COPY": tr("DO NOT COPY"),
                    "CONFIDENTIAL": tr("CONFIDENTIAL"),
                    "FOR AUDIT ONLY": tr("FOR AUDIT ONLY"),
                    "SAMPLE": tr("SAMPLE"),
                }
                new_wm_text = preset_texts.get(preset_msgid, self._txt_wm_input.text())
                self._wm_preset_rendered = new_wm_text
                self._txt_wm_input.blockSignals(True)
                self._txt_wm_input.setText(new_wm_text)
                self._txt_wm_input.blockSignals(False)
                if (
                    hasattr(self, 'canvas')
                    and hasattr(self.canvas, 'watermark_item')
                    and self.canvas.watermark_item.text == prev_wm_text
                ):
                    self.canvas.watermark_item.set_text(new_wm_text)
        if hasattr(self, '_btn_choose_img'):
            self._btn_choose_img.setText(tr("Choose Image..."))
        if hasattr(self, '_lbl_wm_place'):
            self._lbl_wm_place.setText(tr("Placement:"))
        if hasattr(self, '_combo_wm_place') and self._combo_wm_place.count() >= 5:
            self._combo_wm_place.setItemText(0, tr("Tiled"))
            self._combo_wm_place.setItemText(1, tr("Center"))
            self._combo_wm_place.setItemText(2, tr("Bottom Right"))
            self._combo_wm_place.setItemText(3, tr("Top Left"))
            self._combo_wm_place.setItemText(4, tr("Free Drag"))
        if hasattr(self, '_lbl_wm_color'):
            self._lbl_wm_color.setText(tr("Color:"))
        if hasattr(self, '_lbl_wm_opacity') and hasattr(self, '_slider_opacity'):
            self._lbl_wm_opacity.setText(f"{tr('Opacity:')} {self._slider_opacity.value()}%")
        if hasattr(self, '_lbl_wm_angle') and hasattr(self, '_slider_angle'):
            self._lbl_wm_angle.setText(f"{tr('Angle:')} {self._slider_angle.value()}°")
        if hasattr(self, '_lbl_wm_size') and hasattr(self, '_slider_size'):
            self._lbl_wm_size.setText(f"{tr('Size:')} {self._slider_size.value()}pt")
        if hasattr(self, '_lbl_wm_removal'):
            self._lbl_wm_removal.setText(tr("Removal Tools:"))
        if hasattr(self, '_btn_brush_remove'):
            self._btn_brush_remove.setText(tr("Manual Brush"))
        if hasattr(self, '_btn_box_remove'):
            self._btn_box_remove.setText(tr("Smart Box"))
        if hasattr(self, '_lbl_brush_size') and hasattr(self, '_slider_brush_size'):
            self._lbl_brush_size.setText(f"{tr('Brush:')} {self._slider_brush_size.value()}px")
        if hasattr(self, '_btn_wm_overwrite'):
            self._btn_wm_overwrite.setText(tr("Overwrite"))
        if hasattr(self, '_btn_wm_save_as'):
            self._btn_wm_save_as.setText(tr("Save As"))

        # Status bar
        if hasattr(self, '_btn_zoom_out'):
            self._btn_zoom_out.setToolTip(tr("Zoom Out"))
        if hasattr(self, '_btn_zoom_in'):
            self._btn_zoom_in.setToolTip(tr("Zoom In"))
        if hasattr(self, '_btn_zoom_1_1'):
            self._btn_zoom_1_1.setToolTip(tr("Actual Size"))
        if hasattr(self, '_btn_zoom_fit'):
            self._btn_zoom_fit.setToolTip(tr("Fit to Window"))
        self._update_image_info_label()
