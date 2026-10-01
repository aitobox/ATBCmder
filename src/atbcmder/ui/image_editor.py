"""
Image Editor Dialog.

Provides a rich editing interface for images (Crop, Heal, Annotation, etc.)
with a canvas that supports zooming, panning, and transparency rendering.
"""

from __future__ import annotations

import math
import os
import datetime
from enum import Enum
import numpy as np
from PySide6.QtCore import Qt, QRectF, QSize, Signal, QObject, QRunnable, QThreadPool, QPointF, QRect
from PySide6.QtGui import (
    QPixmap, QImageReader, QPainter, QBrush, QColor, QIcon, QImage,
    QTransform, QPainterPath, QPen, QPolygonF, QFont, QKeySequence, QShortcut,
    QCloseEvent
)
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QApplication,
    QGraphicsView, QGraphicsScene, QGraphicsItem, QGraphicsPixmapItem, QGraphicsTextItem,
    QGraphicsLineItem, QGraphicsRectItem, QGraphicsPathItem,
    QStackedWidget, QPushButton, QLabel, QFrame, QSizePolicy, QMessageBox,
    QSlider, QColorDialog, QListWidget, QListWidgetItem, QGroupBox, QSplitter,
    QLineEdit, QComboBox
)

from ..core.i18n import tr


class CheckerboardScene(QGraphicsScene):
    """A QGraphicsScene that draws a standard checkerboard background for transparent images."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.square_size = 10
        self.color1 = QColor(255, 255, 255)
        self.color2 = QColor(204, 204, 204)
        self._disable_bg = False

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        if self._disable_bg:
            return
            
        """Draw the gray and white checkerboard pattern."""
        painter.save()
        painter.fillRect(rect, self.color1)

        left = int(rect.left()) - (int(rect.left()) % self.square_size)
        top = int(rect.top()) - (int(rect.top()) % self.square_size)
        
        for y in range(top, int(rect.bottom()), self.square_size):
            for x in range(left, int(rect.right()), self.square_size):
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
        self.text = tr("DO NOT COPY / 严禁复制")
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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = CheckerboardScene(self)
        self.setScene(self.scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

        # Disable scrollbars, we will handle panning via drag
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.pixmap_item = None
        self._zoom = 1.0
        self.aspect_ratio: float | None = None

        self.current_tool = ToolType.NONE
        self.tool_start_pos = None
        self.current_item = None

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

    def set_tool(self, tool: ToolType) -> None:
        self.current_tool = tool
        if tool == ToolType.NONE:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            
        # Clean up temporary tool items if switching
        if self.current_item and tool not in (ToolType.FREEHAND, ToolType.RECTANGLE, ToolType.ARROW, ToolType.WATERMARK_BRUSH, ToolType.WATERMARK_BOX):
            if tool != ToolType.CROP or self.current_tool != ToolType.CROP:
                # If we were cropping and switch away, remove crop box.
                self.scene.removeItem(self.current_item)
                self.current_item = None

    def set_crop_mode(self, enabled: bool) -> None:
        self.set_tool(ToolType.CROP if enabled else ToolType.NONE)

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
            view_w = self.viewport().width()
            scene_w = max(1, self.scene.sceneRect().width())
            self._zoom = view_w / scene_w
            self._notify_zoom()

    def _notify_zoom(self) -> None:
        dialog = self.window()
        if hasattr(dialog, '_update_zoom_label'):
            dialog._update_zoom_label(self._zoom)

    def _on_image_error(self, err: str) -> None:
        # We can emit a signal or just show a message box. Since we don't have a parent, we just print or use QMessageBox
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

    def mousePressEvent(self, event):
        if self.current_tool != ToolType.NONE and event.button() == Qt.MouseButton.LeftButton:
            self.tool_start_pos = self.mapToScene(event.pos())

            if self.current_tool in (ToolType.CROP, ToolType.MOSAIC):
                if self.current_item:
                    self.scene.removeItem(self.current_item)
                self.current_item = QGraphicsRectItem(QRectF(self.tool_start_pos, self.tool_start_pos))
                if self.current_tool == ToolType.CROP:
                    self.current_item.setPen(QPen(QColor(0, 120, 215), 2, Qt.PenStyle.DashLine))
                else:
                    self.current_item.setPen(QPen(QColor(100, 100, 100), 2, Qt.PenStyle.DotLine))
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.RECTANGLE:
                self.current_item = QGraphicsRectItem(QRectF(self.tool_start_pos, self.tool_start_pos))
                self.current_item.setPen(QPen(self.anno_color, self.anno_width))
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.FREEHAND:
                self.current_item = QGraphicsPathItem()
                self.current_item.setPen(QPen(self.anno_color, self.anno_width,
                                              Qt.PenStyle.SolidLine,
                                              Qt.PenCapStyle.RoundCap,
                                              Qt.PenJoinStyle.RoundJoin))
                path = QPainterPath(self.tool_start_pos)
                self.current_item.setPath(path)
                self.scene.addItem(self.current_item)

            elif self.current_tool == ToolType.ARROW:
                self.current_item = QGraphicsPathItem()
                self.current_item.setPen(QPen(self.anno_color, self.anno_width,
                                              Qt.PenStyle.SolidLine,
                                              Qt.PenCapStyle.RoundCap,
                                              Qt.PenJoinStyle.RoundJoin))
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

                # Create an editable text item at click position
                text_item = QGraphicsTextItem(tr("Double-click to edit"))
                font = QFont(self.anno_font_family)
                font.setPointSize(self.anno_font_size)
                text_item.setFont(font)
                text_item.setDefaultTextColor(self.anno_color)
                text_item.setPos(self.tool_start_pos)
                text_item.setFlags(
                    QGraphicsTextItem.GraphicsItemFlag.ItemIsMovable |
                    QGraphicsTextItem.GraphicsItemFlag.ItemIsSelectable
                )
                text_item.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
                self.scene.addItem(text_item)
                label = self._next_label(ToolType.TEXT)
                self.annotation_added.emit(text_item, ToolType.TEXT, label)
                return

            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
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
                path = QPainterPath(self.tool_start_pos)
                path.lineTo(current_pos)
                angle = math.atan2(current_pos.y() - self.tool_start_pos.y(),
                                   current_pos.x() - self.tool_start_pos.x())
                head_len = max(12, self.anno_width * 4)
                arrow_p1 = current_pos - QPointF(math.cos(angle + math.pi / 6) * head_len,
                                                 math.sin(angle + math.pi / 6) * head_len)
                arrow_p2 = current_pos - QPointF(math.cos(angle - math.pi / 6) * head_len,
                                                 math.sin(angle - math.pi / 6) * head_len)
                path.moveTo(current_pos)
                path.lineTo(arrow_p1)
                path.moveTo(current_pos)
                path.lineTo(arrow_p2)
                self.current_item.setPath(path)

            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.current_tool != ToolType.NONE and event.button() == Qt.MouseButton.LeftButton:
            self._hide_guides()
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
                # Persist the item and emit signal
                if self.current_item is not None:
                    label = self._next_label(self.current_tool)
                    self.annotation_added.emit(self.current_item, self.current_tool, label)
                self.current_item = None
            self.tool_start_pos = None
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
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
        right_panel.setObjectName("ImageEditorRightPanel")
        right_panel.setFixedWidth(340)
        
        right_layout = QHBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # 2.a Settings Stacked Widget
        self.tools_stack = QStackedWidget(right_panel)
        
        self.current_image = QImage()
        self._fine_rot_base_image: QImage | None = None
        # Undo/Redo stacks: each entry is (QImage snapshot, [graphics items removed])
        self._undo_stack: list[tuple[QImage, list]] = []
        self._redo_stack: list[tuple[QImage, list]] = []
        # Track live annotation graphics items: list of (QGraphicsItem, label_str)
        self._annotations: list[tuple[object, str]] = []

        # Tool panels
        self.panel_crop = self._create_crop_panel()
        self.panel_heal = self._create_heal_panel()
        self.panel_annotation = self._create_annotation_panel()
        self.panel_watermark = self._create_watermark_panel()
        self.tools_stack.addWidget(self.panel_crop)
        self.tools_stack.addWidget(self.panel_heal)
        self.tools_stack.addWidget(self.panel_annotation)
        self.tools_stack.addWidget(self.panel_watermark)

        right_layout.addWidget(self.tools_stack, stretch=1)
        self._init_tool_strip(right_panel, right_layout)
        main_layout.addWidget(right_panel)

        # Wire annotation signal
        self.canvas.annotation_added.connect(self._on_annotation_added)

        # Undo / Redo keyboard shortcuts
        undo_sc = QShortcut(QKeySequence.StandardKey.Undo, self)
        undo_sc.activated.connect(self._undo)
        redo_sc = QShortcut(QKeySequence.StandardKey.Redo, self)
        redo_sc.activated.connect(self._redo)

        # Save & Viewport Shortcuts
        QShortcut(QKeySequence.StandardKey.Save, self).activated.connect(self._save_overwrite)
        QShortcut(QKeySequence.StandardKey.SaveAs, self).activated.connect(self._save_as)
        QShortcut(QKeySequence.StandardKey.Copy, self).activated.connect(self._copy_to_clipboard)
        QShortcut(QKeySequence(Qt.Key.Key_0 | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_fit_window)
        QShortcut(QKeySequence(Qt.Key.Key_1 | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_actual_size)
        QShortcut(QKeySequence(Qt.Key.Key_Equal | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_in)
        QShortcut(QKeySequence(Qt.Key.Key_Minus | Qt.KeyboardModifier.ControlModifier), self).activated.connect(self.canvas.zoom_out)

    def _get_icon(self, icon_name: str) -> QIcon:
        stem = icon_name[:-4] if icon_name.endswith(".png") else icon_name
        from .utils import get_app_icon_by_name
        styled = get_app_icon_by_name(stem, 32)
        if not styled.isNull():
            return styled
        base_dir = os.path.dirname(os.path.dirname(__file__))
        path = os.path.join(base_dir, "resources", "icons", icon_name)
        return QIcon(path)

    def _add_tool_button(self, layout: QVBoxLayout, text: str, icon_name: str, stack_index: int):
        btn = QPushButton()
        btn.setIcon(self._get_icon(icon_name))
        btn.setToolTip(text)
        btn.setIconSize(QSize(32, 32))
        btn.setFixedSize(56, 56)
        btn.clicked.connect(lambda _, idx=stack_index: self.tools_stack.setCurrentIndex(idx))
        layout.addWidget(btn)

    def _init_tool_strip(self, right_panel: QWidget, right_layout: QHBoxLayout):
        self.icon_strip = QWidget(right_panel)
        self.icon_strip.setObjectName("ImageEditorIconStrip")
        self.icon_strip.setFixedWidth(64)
        strip_layout = QVBoxLayout(self.icon_strip)
        strip_layout.setContentsMargins(0, 16, 0, 16)
        strip_layout.setSpacing(16)
        strip_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self._add_tool_button(strip_layout, tr("Crop"),      "image-crop.png",        0)
        self._add_tool_button(strip_layout, tr("Heal"),      "image-red-eye.png",     1)
        self._add_tool_button(strip_layout, tr("Annotate"),  "draw-freehand.png",     2)
        self._add_tool_button(strip_layout, tr("Watermark"), "document-properties.png", 3)

        right_layout.addWidget(self.icon_strip)

    def _create_placeholder_panel(self, title_key: str) -> QWidget:
        """Generic placeholder panel for tools not yet implemented."""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        title_label = QLabel(tr(title_key))
        title_label.setStyleSheet("font-weight: bold; font-size: 14px; margin-bottom: 4px;")
        layout.addWidget(title_label)

        placeholder = QLabel(tr("Coming soon"))
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setStyleSheet("color: #aaa; font-size: 12px;")
        layout.addWidget(placeholder, stretch=1)

        return panel

    def _create_watermark_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Header with Title and Clear button
        header_layout = QHBoxLayout()
        title_label = QLabel(tr("Watermark"))
        title_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        header_layout.addWidget(title_label)
        header_layout.addStretch()

        btn_clear = QPushButton(tr("Clear"))
        btn_clear.setFixedHeight(26)
        btn_clear.setStyleSheet("padding: 2px 8px; font-size: 12px;")
        header_layout.addWidget(btn_clear)
        layout.addLayout(header_layout)

        ICON_SZ = QSize(18, 18)

        def _btn(icon_name: str, label: str, checkable: bool = False) -> QPushButton:
            b = QPushButton(self._get_icon(icon_name), label)
            b.setCheckable(checkable)
            b.setIconSize(ICON_SZ)
            return b

        # Mode Switcher (Add Watermark vs Remove Watermark) - one button per line
        mode_layout = QVBoxLayout()
        mode_layout.setSpacing(4)
        btn_mode_add = _btn("document-properties.png", tr("Add Watermark"), checkable=True)
        btn_mode_add.setChecked(True)
        btn_mode_remove = _btn("image-red-eye.png", tr("Remove Watermark"), checkable=True)
        mode_layout.addWidget(btn_mode_add)
        mode_layout.addWidget(btn_mode_remove)
        layout.addLayout(mode_layout)

        # Container for Add mode
        widget_add = QWidget()
        add_layout = QVBoxLayout(widget_add)
        add_layout.setContentsMargins(0, 0, 0, 0)
        add_layout.setSpacing(6)

        # Presets
        add_layout.addWidget(QLabel(tr("Presets:")))
        preset_layout = QVBoxLayout()
        preset_layout.setSpacing(4)
        btn_pre_tiled = _btn("document-properties.png", tr("Tiled Anti-Copy"))
        btn_pre_stamp = _btn("cm_checksumverify.png", tr("Confidential Stamp"))
        btn_pre_banner = _btn("cm_view.png", tr("Audit Banner"))
        btn_pre_single = _btn("image-crop.png", tr("Single Mark"))
        preset_layout.addWidget(btn_pre_tiled)
        preset_layout.addWidget(btn_pre_stamp)
        preset_layout.addWidget(btn_pre_banner)
        preset_layout.addWidget(btn_pre_single)
        add_layout.addLayout(preset_layout)

        # Content Source
        type_layout = QHBoxLayout()
        type_layout.addWidget(QLabel(tr("Type:")))
        combo_type = QComboBox()
        combo_type.addItem(tr("Text Watermark"), "text")
        combo_type.addItem(tr("Image Watermark"), "image")
        type_layout.addWidget(combo_type)
        add_layout.addLayout(type_layout)

        txt_input = QLineEdit(tr("DO NOT COPY / 严禁复制"))
        txt_input.setPlaceholderText(tr("Enter watermark text..."))
        add_layout.addWidget(txt_input)

        btn_choose_img = _btn("document-open.png", tr("Choose Image..."))
        btn_choose_img.hide()
        add_layout.addWidget(btn_choose_img)

        # Placement Dropdown
        place_layout = QHBoxLayout()
        place_label = QLabel(tr("Placement:"))
        combo_place = QComboBox()
        combo_place.addItem(tr("Tiled"), WatermarkPlacement.TILED)
        combo_place.addItem(tr("Center"), WatermarkPlacement.CENTER)
        combo_place.addItem(tr("Bottom Right"), WatermarkPlacement.BOTTOM_RIGHT)
        combo_place.addItem(tr("Top Left"), WatermarkPlacement.TOP_LEFT)
        combo_place.addItem(tr("Free Drag"), WatermarkPlacement.FREE)
        place_layout.addWidget(place_label)
        place_layout.addWidget(combo_place)
        add_layout.addLayout(place_layout)

        # Color Palette Row
        color_layout = QHBoxLayout()
        color_layout.addWidget(QLabel(tr("Color:")))
        color_layout.addStretch()
        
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
        add_layout.addLayout(color_layout)

        # Opacity Slider
        opacity_layout = QHBoxLayout()
        opacity_label = QLabel(f"{tr('Opacity:')} 30%")
        slider_opacity = QSlider(Qt.Orientation.Horizontal)
        slider_opacity.setRange(5, 100)
        slider_opacity.setValue(30)
        opacity_layout.addWidget(opacity_label)
        opacity_layout.addWidget(slider_opacity)
        add_layout.addLayout(opacity_layout)

        # Angle Slider
        angle_layout = QHBoxLayout()
        angle_label = QLabel(f"{tr('Angle:')} 45°")
        slider_angle = QSlider(Qt.Orientation.Horizontal)
        slider_angle.setRange(-180, 180)
        slider_angle.setValue(45)
        angle_layout.addWidget(angle_label)
        angle_layout.addWidget(slider_angle)
        add_layout.addLayout(angle_layout)

        # Size Slider
        size_layout = QHBoxLayout()
        size_label = QLabel(f"{tr('Size:')} 24pt")
        slider_size = QSlider(Qt.Orientation.Horizontal)
        slider_size.setRange(10, 80)
        slider_size.setValue(24)
        size_layout.addWidget(size_label)
        size_layout.addWidget(slider_size)
        add_layout.addLayout(size_layout)

        layout.addWidget(widget_add)

        # Container for Remove mode
        widget_remove = QWidget()
        remove_layout = QVBoxLayout(widget_remove)
        remove_layout.setContentsMargins(0, 0, 0, 0)
        remove_layout.setSpacing(6)
        widget_remove.hide()

        remove_layout.addWidget(QLabel(tr("Removal Tools:")))
        btn_brush_remove = _btn("draw-freehand.png", tr("Manual Brush"), checkable=True)
        btn_box_remove = _btn("image-crop.png", tr("Smart Box"), checkable=True)
        remove_layout.addWidget(btn_brush_remove)
        remove_layout.addWidget(btn_box_remove)

        # Brush Size
        b_size_layout = QHBoxLayout()
        b_size_label = QLabel(f"{tr('Brush:')} 20px")
        slider_brush_size = QSlider(Qt.Orientation.Horizontal)
        slider_brush_size.setRange(5, 60)
        slider_brush_size.setValue(20)
        b_size_layout.addWidget(b_size_label)
        b_size_layout.addWidget(slider_brush_size)
        remove_layout.addLayout(b_size_layout)

        layout.addWidget(widget_remove)

        layout.addStretch(1)

        # Save row
        action_layout = QVBoxLayout()
        action_layout.setSpacing(4)
        btn_overwrite = _btn("document-save.png",    tr("Overwrite"))
        btn_save_as   = _btn("document-save-as.png", tr("Save As"))
        btn_overwrite.clicked.connect(self._save_overwrite)
        btn_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(btn_overwrite)
        action_layout.addWidget(btn_save_as)
        layout.addLayout(action_layout)

        # Wire Mode switching
        def _switch_mode(is_add: bool):
            btn_mode_add.setChecked(is_add)
            btn_mode_remove.setChecked(not is_add)
            widget_add.setVisible(is_add)
            widget_remove.setVisible(not is_add)
            if is_add:
                self.canvas.set_tool(ToolType.NONE)
                self.canvas.watermark_item.setVisible(True)
            else:
                self.canvas.watermark_item.setVisible(False)
                if not btn_brush_remove.isChecked() and not btn_box_remove.isChecked():
                    btn_brush_remove.setChecked(True)
                    self.canvas.set_tool(ToolType.WATERMARK_BRUSH)

        btn_mode_add.clicked.connect(lambda: _switch_mode(True))
        btn_mode_remove.clicked.connect(lambda: _switch_mode(False))

        # Clear button
        def _on_clear_watermark():
            self.canvas.watermark_item.setVisible(False)
            self.canvas.watermark_item.set_pixmap(None)
            self.canvas.set_tool(ToolType.NONE)
            if btn_brush_remove.isChecked():
                btn_brush_remove.setChecked(False)
            if btn_box_remove.isChecked():
                btn_box_remove.setChecked(False)

        btn_clear.clicked.connect(_on_clear_watermark)

        # Helper to activate watermark
        def _ensure_watermark_active():
            if not self.canvas.watermark_item.isVisible():
                self.canvas.watermark_item.setVisible(True)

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
        def _apply_preset(preset: WatermarkPreset, text: str, angle: int, place: WatermarkPlacement):
            _ensure_watermark_active()
            combo_type.setCurrentIndex(0)
            self.canvas.watermark_item.set_pixmap(None)
            self.canvas.watermark_item.set_preset(preset)
            self.canvas.watermark_item.set_text(text)
            self.canvas.watermark_item.set_angle(angle)
            self.canvas.watermark_item.set_placement(place)
            txt_input.setText(text)
            slider_angle.setValue(angle)
            for i in range(combo_place.count()):
                if combo_place.itemData(i) == place:
                    combo_place.setCurrentIndex(i)
                    break

        btn_pre_tiled.clicked.connect(lambda: _apply_preset(WatermarkPreset.TILED, tr("DO NOT COPY / 严禁复制"), 45, WatermarkPlacement.TILED))
        btn_pre_stamp.clicked.connect(lambda: _apply_preset(WatermarkPreset.STAMP, tr("CONFIDENTIAL / 机密文件"), -15, WatermarkPlacement.CENTER))
        btn_pre_banner.clicked.connect(lambda: _apply_preset(WatermarkPreset.BANNER, tr("FOR AUDIT ONLY / 仅供审核使用"), 0, WatermarkPlacement.BOTTOM_RIGHT))
        btn_pre_single.clicked.connect(lambda: _apply_preset(WatermarkPreset.SINGLE, tr("SAMPLE / 示例水印"), 0, WatermarkPlacement.BOTTOM_RIGHT))

        # Choose image
        def _choose_img():
            from PySide6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(self, tr("Choose Image..."), "", "Images (*.png *.jpg *.jpeg *.bmp *.svg)")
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
        mask_arr = np.frombuffer(ptr, np.uint8).reshape((h, w)).copy()
        
        try:
            from atbcmder.utils import cv_tools
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            mat = cv_tools.qimage_to_cv(self.current_image)
            inpainted_mat = cv_tools.inpaint_mask(mat, mask_arr)
            new_img = cv_tools.cv_to_qimage(inpainted_mat)
            self._push_undo()
            self.current_image = new_img
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
        except Exception as e:
            import logging
            logging.error(f"Inpainting failed: {e}")
        finally:
            QApplication.restoreOverrideCursor()

    def _apply_box_inpaint(self, rect: QRect):
        if self.current_image.isNull() or rect.width() <= 0 or rect.height() <= 0:
            return
        img_rect = rect.intersected(self.current_image.rect())
        if img_rect.width() <= 0 or img_rect.height() <= 0:
            return
        try:
            from atbcmder.utils import cv_tools
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            mat = cv_tools.qimage_to_cv(self.current_image)
            inpainted_mat = cv_tools.inpaint_smart_rect(mat, (img_rect.x(), img_rect.y(), img_rect.width(), img_rect.height()))
            new_img = cv_tools.cv_to_qimage(inpainted_mat)
            self._push_undo()
            self.current_image = new_img
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
        except Exception as e:
            import logging
            logging.error(f"Smart box inpainting failed: {e}")
        finally:
            QApplication.restoreOverrideCursor()

    def _create_heal_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        title_label = QLabel(tr("Touch-up / Healing"))
        title_label.setStyleSheet("font-weight: bold; font-size: 14px; margin-bottom: 4px;")
        layout.addWidget(title_label)

        # Intensity Slider
        intensity_layout = QHBoxLayout()
        lbl_intensity = QLabel(f"{tr('Intensity:')} 60%")
        slider_intensity = QSlider(Qt.Orientation.Horizontal)
        slider_intensity.setRange(10, 100)
        slider_intensity.setValue(60)
        intensity_layout.addWidget(lbl_intensity)
        intensity_layout.addWidget(slider_intensity)
        layout.addLayout(intensity_layout)

        slider_intensity.valueChanged.connect(lambda val: lbl_intensity.setText(f"{tr('Intensity:')} {val}%"))

        ICON_SZ = QSize(18, 18)

        def _btn(icon_name: str, label: str) -> QPushButton:
            b = QPushButton(self._get_icon(icon_name), label)
            b.setIconSize(ICON_SZ)
            return b

        # Action buttons
        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(4)

        btn_contrast = _btn("cm_checksumverify.png", tr("Contrast Enhance"))
        btn_contrast.clicked.connect(lambda: self._apply_cv_filter("text_contrast_enhance", slider_intensity.value() / 100.0))
        btn_layout.addWidget(btn_contrast)

        btn_bw = _btn("document-properties.png", tr("B&W Document"))
        btn_bw.clicked.connect(lambda: self._apply_cv_filter("text_bw_document"))
        btn_layout.addWidget(btn_bw)

        btn_soft = _btn("cm_view.png", tr("Soft Enhance"))
        btn_soft.clicked.connect(lambda: self._apply_cv_filter("soft_enhance", slider_intensity.value() / 100.0))
        btn_layout.addWidget(btn_soft)

        btn_beautify = _btn("image-red-eye.png", tr("Portrait Beautify"))
        btn_beautify.clicked.connect(lambda: self._apply_cv_filter("portrait_beautify", slider_intensity.value() / 100.0))
        btn_layout.addWidget(btn_beautify)

        btn_upscale = _btn("zoom-in.png", tr("2x HD Upscale"))
        btn_upscale.clicked.connect(lambda: self._apply_cv_filter("hd_upscale_lanczos"))
        btn_layout.addWidget(btn_upscale)

        layout.addLayout(btn_layout)
        layout.addStretch()

        # Save row
        action_layout = QVBoxLayout()
        action_layout.setSpacing(4)
        btn_overwrite = _btn("document-save.png",    tr("Overwrite"))
        btn_save_as   = _btn("document-save-as.png", tr("Save As"))
        btn_overwrite.clicked.connect(self._save_overwrite)
        btn_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(btn_overwrite)
        action_layout.addWidget(btn_save_as)
        layout.addLayout(action_layout)

        return panel

    def _apply_cv_filter(self, filter_name: str, intensity: float | None = None):
        if self.current_image.isNull():
            return
            
        try:
            from atbcmder.utils import cv_tools
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            
            mat = cv_tools.qimage_to_cv(self.current_image)
            func = getattr(cv_tools, filter_name)
            
            if intensity is not None and filter_name in ("text_contrast_enhance", "soft_enhance", "portrait_beautify"):
                processed_mat = func(mat, intensity=intensity)
            else:
                processed_mat = func(mat)
            
            new_image = cv_tools.cv_to_qimage(processed_mat)
            self._push_undo()
            self.current_image = new_image
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()
        except Exception as e:
            import logging
            logging.error(f"Failed to apply {filter_name}: {e}")
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, tr("Error"), tr(f"Filter failed: {e}"))
        finally:
            QApplication.restoreOverrideCursor()

    def _create_crop_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        title_label = QLabel(tr("Crop & Transform"))
        title_label.setStyleSheet("font-weight: bold; font-size: 14px; margin-bottom: 4px;")
        layout.addWidget(title_label)

        ICON_SZ = QSize(18, 18)

        def _btn(icon_name: str, label: str, checkable: bool = False) -> QPushButton:
            b = QPushButton(self._get_icon(icon_name), label)
            b.setCheckable(checkable)
            b.setIconSize(ICON_SZ)
            return b

        # Crop row
        crop_layout = QVBoxLayout()
        crop_layout.setSpacing(4)

        ratio_layout = QHBoxLayout()
        ratio_layout.addWidget(QLabel(tr("Aspect Ratio:")))
        combo_ratio = QComboBox()
        combo_ratio.addItem(tr("Free"), None)
        combo_ratio.addItem("1:1", 1.0)
        combo_ratio.addItem("4:3", 4.0 / 3.0)
        combo_ratio.addItem("16:9", 16.0 / 9.0)
        combo_ratio.addItem("3:2", 3.0 / 2.0)
        combo_ratio.addItem("9:16", 9.0 / 16.0)
        ratio_layout.addWidget(combo_ratio)
        crop_layout.addLayout(ratio_layout)

        combo_ratio.currentIndexChanged.connect(lambda idx: setattr(self.canvas, 'aspect_ratio', combo_ratio.itemData(idx)))

        btn_start_crop = _btn("image-crop.png", tr("Select Area"), checkable=True)
        btn_apply_crop = _btn("edit-cut.png",   tr("Apply Crop"))
        crop_layout.addWidget(btn_start_crop)
        crop_layout.addWidget(btn_apply_crop)
        layout.addLayout(crop_layout)

        # ── Resize Image section ────────────────────────────────────
        from PySide6.QtWidgets import QSpinBox, QGroupBox, QRadioButton, QButtonGroup
        resize_group = QGroupBox(tr("Resize Image"))
        resize_group_layout = QVBoxLayout(resize_group)
        resize_group_layout.setContentsMargins(8, 8, 8, 8)
        resize_group_layout.setSpacing(6)

        # Mode selector: Proportional | Custom Size
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self._radio_proportional = QRadioButton(tr("Proportional"))
        self._radio_custom_size  = QRadioButton(tr("Custom Size"))
        self._radio_proportional.setChecked(True)
        self._resize_mode_group = QButtonGroup(resize_group)
        self._resize_mode_group.addButton(self._radio_proportional, 0)
        self._resize_mode_group.addButton(self._radio_custom_size,  1)
        mode_row.addWidget(self._radio_proportional)
        mode_row.addWidget(self._radio_custom_size)
        mode_row.addStretch()
        resize_group_layout.addLayout(mode_row)

        # W × H inputs
        wh_layout = QHBoxLayout()
        wh_layout.setSpacing(4)

        wh_layout.addWidget(QLabel(tr("W:")))
        self._spin_resize_w = QSpinBox()
        self._spin_resize_w.setRange(1, 32768)
        self._spin_resize_w.setValue(self.current_image.width() if not self.current_image.isNull() else 100)
        wh_layout.addWidget(self._spin_resize_w)

        wh_layout.addWidget(QLabel(tr("H:")))
        self._spin_resize_h = QSpinBox()
        self._spin_resize_h.setRange(1, 32768)
        self._spin_resize_h.setValue(self.current_image.height() if not self.current_image.isNull() else 100)
        wh_layout.addWidget(self._spin_resize_h)

        resize_group_layout.addLayout(wh_layout)

        # Scale % row (only meaningful in Proportional mode)
        scale_row = QHBoxLayout()
        scale_row.setSpacing(4)
        self._lbl_scale = QLabel(tr("Scale:"))
        scale_row.addWidget(self._lbl_scale)
        self._spin_scale = QSpinBox()
        self._spin_scale.setRange(1, 1000)
        self._spin_scale.setValue(100)
        self._spin_scale.setSuffix("%")
        self._spin_scale.setFixedWidth(65)
        scale_row.addWidget(self._spin_scale)
        scale_row.addStretch()
        resize_group_layout.addLayout(scale_row)

        # Quick preset buttons: 25%, 50%, 75%, 150%, 200%
        preset_row = QHBoxLayout()
        preset_row.setSpacing(4)

        def _preset_btn(pct: int) -> QPushButton:
            b = QPushButton(f"{pct}%")
            b.setFixedHeight(22)
            b.setStyleSheet("padding: 0 4px; font-size: 11px;")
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
        btn_apply_resize = QPushButton(self._get_icon("image-crop.png"), tr("Apply Resize"))
        btn_apply_resize.setIconSize(ICON_SZ)
        btn_apply_resize.clicked.connect(self._apply_resize)
        resize_group_layout.addWidget(btn_apply_resize)

        layout.addWidget(resize_group)

        # Rotate row
        rot_layout = QVBoxLayout()
        rot_layout.setSpacing(4)

        # Straighten slider
        fine_rot_header = QHBoxLayout()
        self._lbl_fine_rot = QLabel(f"{tr('Straighten:')} 0°")
        btn_reset_rot = QPushButton(tr("Reset"))
        btn_reset_rot.setFixedHeight(24)
        btn_reset_rot.setStyleSheet("padding: 2px 8px; font-size: 12px;")
        fine_rot_header.addWidget(self._lbl_fine_rot)
        fine_rot_header.addStretch()
        fine_rot_header.addWidget(btn_reset_rot)
        rot_layout.addLayout(fine_rot_header)

        self._slider_fine_rot = QSlider(Qt.Orientation.Horizontal)
        self._slider_fine_rot.setRange(-45, 45)
        self._slider_fine_rot.setValue(0)
        rot_layout.addWidget(self._slider_fine_rot)

        def _on_fine_rot_changed(angle: int):
            self._lbl_fine_rot.setText(f"{tr('Straighten:')} {angle}°")
            if self.current_image.isNull():
                return
            if self._fine_rot_base_image is None or self._fine_rot_base_image.isNull():
                self._fine_rot_base_image = self.current_image.copy()
                self._push_undo()

            if angle == 0:
                self.current_image = self._fine_rot_base_image.copy()
            else:
                transform = QTransform().rotate(angle)
                self.current_image = self._fine_rot_base_image.transformed(transform, Qt.TransformationMode.SmoothTransformation)
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

        def _on_reset_fine_rot():
            if self._fine_rot_base_image is not None and not self._fine_rot_base_image.isNull():
                self.current_image = self._fine_rot_base_image.copy()
                self.canvas.set_image(self.current_image)
                self._update_image_info_label()
            self._fine_rot_base_image = None
            self._slider_fine_rot.blockSignals(True)
            self._slider_fine_rot.setValue(0)
            self._lbl_fine_rot.setText(f"{tr('Straighten:')} 0°")
            self._slider_fine_rot.blockSignals(False)

        self._slider_fine_rot.valueChanged.connect(_on_fine_rot_changed)
        btn_reset_rot.clicked.connect(_on_reset_fine_rot)

        btn_rot_ccw = _btn("object-rotate-left.png",  tr("Rotate Left"))
        btn_rot_cw  = _btn("object-rotate-right.png", tr("Rotate Right"))
        rot_layout.addWidget(btn_rot_ccw)
        rot_layout.addWidget(btn_rot_cw)
        layout.addLayout(rot_layout)

        # Flip row
        flip_layout = QVBoxLayout()
        flip_layout.setSpacing(4)
        btn_flip_h = _btn("object-flip-horizontal.png", tr("Flip H"))
        btn_flip_v = _btn("object-flip-horizontal.png", tr("Flip V"))
        flip_layout.addWidget(btn_flip_h)
        flip_layout.addWidget(btn_flip_v)
        layout.addLayout(flip_layout)

        layout.addStretch()

        btn_start_crop.toggled.connect(self.canvas.set_crop_mode)
        btn_apply_crop.clicked.connect(self._apply_crop)
        btn_rot_ccw.clicked.connect(lambda: self._rotate_image(-90))
        btn_rot_cw.clicked.connect(lambda: self._rotate_image(90))
        btn_flip_h.clicked.connect(lambda: self._flip_image(True, False))
        btn_flip_v.clicked.connect(lambda: self._flip_image(False, True))

        # Save row
        action_layout = QVBoxLayout()
        action_layout.setSpacing(4)
        btn_overwrite = _btn("document-save.png",    tr("Overwrite"))
        btn_save_as   = _btn("document-save-as.png", tr("Save As"))
        btn_overwrite.clicked.connect(self._save_overwrite)
        btn_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(btn_overwrite)
        action_layout.addWidget(btn_save_as)
        layout.addLayout(action_layout)

        return panel


    def _create_annotation_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # ── Title ──────────────────────────────────────────────
        title_label = QLabel(tr("Annotations & Mosaic"))
        title_label.setStyleSheet("font-weight: bold; font-size: 14px; margin-bottom: 4px;")
        layout.addWidget(title_label)

        # ── Undo / Redo row ────────────────────────────────────
        ur_layout = QHBoxLayout()
        ur_layout.setSpacing(4)
        self._btn_undo = QPushButton(self._get_icon("edit-undo.png"), tr("Undo"))
        self._btn_redo = QPushButton(self._get_icon("edit-redo.png"), tr("Redo"))
        self._btn_undo.setIconSize(QSize(16, 16))
        self._btn_redo.setIconSize(QSize(16, 16))
        self._btn_undo.clicked.connect(self._undo)
        self._btn_redo.clicked.connect(self._redo)
        ur_layout.addWidget(self._btn_undo)
        ur_layout.addWidget(self._btn_redo)
        layout.addLayout(ur_layout)

        # ── Tool buttons (2×3 grid) ────────────────────────────
        from PySide6.QtWidgets import QGridLayout
        tools_layout = QGridLayout()
        tools_layout.setSpacing(4)

        def _tb(icon: str, label: str) -> QPushButton:
            b = QPushButton(self._get_icon(icon), label)
            b.setCheckable(True)
            b.setIconSize(QSize(18, 18))
            return b

        btn_rect   = _tb("draw-rectangle.png",   tr("Rectangle"))
        btn_arrow  = _tb("go-next.png",           tr("Arrow"))
        btn_free   = _tb("draw-freehand.png",     tr("Freehand"))
        btn_mosaic = _tb("cm_thumbnailsview.png", tr("Mosaic"))
        btn_text   = _tb("cm_edit.png",           tr("Text"))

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
        color_layout = QHBoxLayout()
        color_layout.setSpacing(4)
        color_layout.addWidget(QLabel(tr("Color:")))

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

        btn_custom = QPushButton(tr("..."))
        btn_custom.setFixedSize(34, 22)
        btn_custom.setToolTip(tr("Custom color"))
        btn_custom.clicked.connect(self._pick_color)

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
        width_layout.setSpacing(6)
        width_layout.addWidget(QLabel(tr("Width:")))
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
        from PySide6.QtWidgets import QFontComboBox, QSpinBox
        font_layout = QHBoxLayout()
        font_layout.setSpacing(6)
        font_layout.addWidget(QLabel(tr("Font:")))

        from PySide6.QtWidgets import QCompleter
        self._font_combo = QFontComboBox()
        self._font_combo.setCurrentFont(QFont(self.canvas.anno_font_family))
        completer = self._font_combo.completer()
        if completer:
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._font_combo.currentFontChanged.connect(self._on_font_family_changed)
        font_layout.addWidget(self._font_combo, stretch=1)

        font_layout.addWidget(QLabel(tr("Size:")))
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 144)
        self._font_size_spin.setValue(self.canvas.anno_font_size)
        self._font_size_spin.setFixedWidth(50)
        self._font_size_spin.valueChanged.connect(self._on_font_size_changed)
        font_layout.addWidget(self._font_size_spin)
        
        layout.addLayout(font_layout)

        # ── Annotation list (collapsible) ──────────────────────
        self._anno_group = QGroupBox(tr("Annotations (%d)") % 0)
        self._anno_group.setCheckable(True)
        self._anno_group.setChecked(False)
        self._anno_group.setFlat(True)
        anno_group_layout = QVBoxLayout(self._anno_group)
        anno_group_layout.setContentsMargins(0, 4, 0, 0)

        self._anno_list = QListWidget()
        self._anno_list.setMaximumHeight(120)
        self._anno_list.setAlternatingRowColors(True)
        anno_group_layout.addWidget(self._anno_list)

        btn_delete_anno = QPushButton(self._get_icon("edit-delete.png"), tr("Delete Selected"))
        btn_delete_anno.setIconSize(QSize(16, 16))
        btn_delete_anno.clicked.connect(self._delete_selected_annotation)
        anno_group_layout.addWidget(btn_delete_anno)
        layout.addWidget(self._anno_group)

        layout.addStretch()

        # ── Save row ───────────────────────────────────────────
        action_layout = QHBoxLayout()
        action_layout.setSpacing(4)
        btn_overwrite = QPushButton(self._get_icon("document-save.png"),    tr("Overwrite"))
        btn_save_as   = QPushButton(self._get_icon("document-save-as.png"), tr("Save As"))
        btn_overwrite.setIconSize(QSize(16, 16))
        btn_save_as.setIconSize(QSize(16, 16))
        btn_overwrite.clicked.connect(self._save_overwrite)
        btn_save_as.clicked.connect(self._save_as)
        action_layout.addWidget(btn_overwrite)
        action_layout.addWidget(btn_save_as)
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

    def _update_selected_items(self, apply_fn) -> None:
        if not hasattr(self.canvas, "scene"):
            return
        for item in self.canvas.scene.selectedItems():
            apply_fn(item)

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
        self._update_selected_items(apply_color)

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
        self._update_selected_items(apply_width)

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
        self._update_selected_items(apply_font)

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
        self._update_selected_items(apply_size)

    # ── Annotation list management ─────────────────────────────────────────────

    def _on_annotation_added(self, item: object, tool: ToolType, label: str) -> None:
        """Called when canvas emits annotation_added."""
        self._annotations.append((item, label))
        list_item = QListWidgetItem(label)
        list_item.setData(Qt.ItemDataRole.UserRole, id(item))
        self._anno_list.addItem(list_item)
        # Update group box title
        self._anno_group.setTitle(tr("Annotations (%d)") % len(self._annotations))
        # Push undo snapshot (image state only; item removal is tracked separately)
        self._push_undo()

    def _delete_selected_annotation(self) -> None:
        row = self._anno_list.currentRow()
        if row < 0 or row >= len(self._annotations):
            return
        item_obj, label = self._annotations.pop(row)
        self._anno_list.takeItem(row)
        self._anno_group.setTitle(tr("Annotations (%d)") % len(self._annotations))
        # Remove from scene
        try:
            self.canvas.scene.removeItem(item_obj)
        except Exception:
            pass

    # ── Undo / Redo ────────────────────────────────────────────────────────────

    def _push_undo(self) -> None:
        """Snapshot current image state for undo."""
        if not self.current_image.isNull():
            self._undo_stack.append(self.current_image.copy())
            self._redo_stack.clear()

    def _undo(self) -> None:
        """Undo last annotation or destructive operation."""
        # First try to undo the last vector annotation item
        if self._annotations:
            item_obj, label = self._annotations.pop()
            # Remove matching list entry
            for i in range(self._anno_list.count()):
                if self._anno_list.item(i).text() == label:
                    self._anno_list.takeItem(i)
                    break
            self._anno_group.setTitle(tr("Annotations (%d)") % len(self._annotations))
            try:
                self.canvas.scene.removeItem(item_obj)
            except Exception:
                pass
            return
        # Then try to undo a pixel-level operation (crop, mosaic, rotate…)
        if self._undo_stack:
            self._redo_stack.append(self.current_image.copy())
            self.current_image = self._undo_stack.pop()
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

    def _redo(self) -> None:
        """Redo last undone pixel-level operation."""
        if self._redo_stack:
            self._undo_stack.append(self.current_image.copy())
            self.current_image = self._redo_stack.pop()
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

    def _apply_mosaic(self, rect: QRect) -> None:
        if not self.current_image.isNull() and rect.width() > 0 and rect.height() > 0:
            img_rect = rect.intersected(self.current_image.rect())
            if img_rect.width() > 0 and img_rect.height() > 0:
                self._push_undo()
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

    def _bake_annotations(self):
        if self.current_image.isNull():
            return
            
        self.canvas.scene._disable_bg = True
        img = self.current_image.copy()
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        
        target_rect = QRectF(img.rect())
        source_rect = self.canvas.pixmap_item.sceneBoundingRect()
        self.canvas.scene.render(painter, target_rect, source_rect)
        painter.end()
        self.canvas.scene._disable_bg = False
        
        self.current_image = img
        for item in self.canvas.scene.items():
            if item not in (self.canvas.pixmap_item, self.canvas._guide_h, self.canvas._guide_v, getattr(self.canvas, 'watermark_item', None)):
                self.canvas.scene.removeItem(item)
                
        if hasattr(self.canvas, 'watermark_item'):
            self.canvas.watermark_item.setVisible(False)
        self.canvas.set_image(self.current_image)

    def _create_status_bar(self) -> QWidget:
        bar = QWidget(self)
        bar.setObjectName("ImageEditorStatusBar")
        bar.setFixedHeight(28)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(6)

        self.lbl_image_info = QLabel()
        layout.addWidget(self.lbl_image_info)
        layout.addStretch()

        def _tool_btn(text: str, tooltip: str, callback, icon_name: str | None = None, min_width: int = 28) -> QPushButton:
            btn = QPushButton()
            if icon_name:
                btn.setIcon(self._get_icon(icon_name))
                btn.setIconSize(QSize(14, 14))
            if text:
                btn.setText(text)
            btn.setToolTip(tooltip)
            btn.setFixedHeight(22)
            btn.setMinimumWidth(min_width)
            btn.clicked.connect(callback)
            return btn

        btn_out = _tool_btn("", tr("Zoom Out"), self.canvas.zoom_out, icon_name="zoom-out.png", min_width=28)
        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(46)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btn_in = _tool_btn("", tr("Zoom In"), self.canvas.zoom_in, icon_name="zoom-in.png", min_width=28)
        btn_1_1 = _tool_btn("1:1", tr("Actual Size"), self.canvas.zoom_actual_size, min_width=36)
        btn_fit = _tool_btn("", tr("Fit to Window"), self.canvas.zoom_fit_window, icon_name="view-fullscreen.png", min_width=28)

        layout.addWidget(btn_out)
        layout.addWidget(self.lbl_zoom)
        layout.addWidget(btn_in)
        layout.addWidget(btn_1_1)
        layout.addWidget(btn_fit)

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
            self._bake_annotations()
            QApplication.clipboard().setImage(self.current_image)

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

        self._push_undo()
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
        self.current_image = img
        self._reset_fine_rot_ui()
        self._update_image_info_label()
        self.canvas.zoom_fit_window()

    def _apply_crop(self) -> None:
        if self.canvas.current_item and not self.current_image.isNull():
            # current_item is the crop rect item when in CROP mode
            scene_rect = self.canvas.current_item.rect()
            img_rect = scene_rect.toRect().intersected(self.current_image.rect())
            if img_rect.width() > 0 and img_rect.height() > 0:
                self._push_undo()
                self.current_image = self.current_image.copy(img_rect)
                self._reset_fine_rot_ui()
                self.canvas.set_crop_mode(False)
                self.canvas.set_image(self.current_image)
                self._update_image_info_label()

    def _rotate_image(self, angle: int) -> None:
        if not self.current_image.isNull():
            self._push_undo()
            transform = QTransform().rotate(angle)
            self.current_image = self.current_image.transformed(transform, Qt.TransformationMode.SmoothTransformation)
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

    def _flip_image(self, horizontal: bool, vertical: bool) -> None:
        if not self.current_image.isNull():
            self._push_undo()
            self.current_image = self.current_image.mirrored(horizontal, vertical)
            self._reset_fine_rot_ui()
            self.canvas.set_image(self.current_image)
            self._update_image_info_label()

    def _is_modified(self) -> bool:
        """Check if any destructive changes or vector annotations have been added."""
        if not self.current_image or self.current_image.isNull():
            return False
        if bool(self._undo_stack):
            return True
        if hasattr(self.canvas, 'watermark_item') and self.canvas.watermark_item.isVisible():
            return True
        for item in self.canvas.scene.items():
            if item not in (self.canvas.pixmap_item, self.canvas._guide_h, self.canvas._guide_v, getattr(self.canvas, 'watermark_item', None)):
                return True
        return False

    def _save_overwrite(self) -> bool:
        if not self.current_image.isNull():
            self._bake_annotations()
            if self.current_image.save(self.filepath):
                self._undo_stack.clear()
                self._redo_stack.clear()
                self.file_saved.emit(self.filepath)
                return True
        return False
                
    def _save_as(self) -> bool:
        from PySide6.QtWidgets import QFileDialog
        if not self.current_image.isNull():
            self._bake_annotations()
            path, _ = QFileDialog.getSaveFileName(self, tr("Save Image As"), self.filepath)
            if path:
                if self.current_image.save(path):
                    self.filepath = path
                    self.setWindowTitle(f"{tr('Image Editor')} - {os.path.basename(path)}")
                    self._undo_stack.clear()
                    self._redo_stack.clear()
                    self.file_saved.emit(path)
                    self._update_image_info_label()
                    return True
        return False

    def closeEvent(self, event: QCloseEvent) -> None:
        """Intercept window close to protect against losing unsaved changes."""
        if self._is_modified():
            base = os.path.basename(self.filepath) if self.filepath else tr("Untitled")
            res = QMessageBox.warning(
                self,
                tr("Unsaved Changes"),
                tr("Image '%s' has unsaved changes.\nDo you want to save before closing?") % base,
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if res == QMessageBox.StandardButton.Save:
                if not self._save_overwrite():
                    event.ignore()
                    return
                self.closed.emit()
                event.accept()
            elif res == QMessageBox.StandardButton.Discard:
                self.closed.emit()
                event.accept()
            else:
                event.ignore()
                return
        else:
            self.closed.emit()
            event.accept()
