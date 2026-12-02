"""Interactive dimmed crop overlay with 8 handles, rule-of-thirds grid, and dimension readout."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem

_HANDLE_PX = 9.0
_HIT_RADIUS_PX = 10.0

_MODE_CURSORS: dict[str, Qt.CursorShape] = {
    "tl": Qt.CursorShape.SizeFDiagCursor,
    "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor,
    "bl": Qt.CursorShape.SizeBDiagCursor,
    "t": Qt.CursorShape.SizeVerCursor,
    "b": Qt.CursorShape.SizeVerCursor,
    "l": Qt.CursorShape.SizeHorCursor,
    "r": Qt.CursorShape.SizeHorCursor,
    "move": Qt.CursorShape.SizeAllCursor,
}


def cursor_for_crop_mode(mode: str | None) -> Qt.CursorShape:
    """Return the cursor shape for a crop hit-test mode."""
    if mode is None:
        return Qt.CursorShape.CrossCursor
    return _MODE_CURSORS.get(mode, Qt.CursorShape.CrossCursor)


def default_crop_rect(bounds: QRectF, aspect_ratio: float | None = None) -> QRectF:
    """Build an initial centered crop rectangle inset to 80% of *bounds*."""
    if bounds.isEmpty():
        return QRectF()
    margin_x = bounds.width() * 0.1
    margin_y = bounds.height() * 0.1
    w = max(1.0, bounds.width() - 2.0 * margin_x)
    h = max(1.0, bounds.height() - 2.0 * margin_y)
    if aspect_ratio is not None and aspect_ratio > 0:
        if w / h > aspect_ratio:
            w = h * aspect_ratio
        else:
            h = w / aspect_ratio
    cx = bounds.center().x()
    cy = bounds.center().y()
    return QRectF(cx - w / 2.0, cy - h / 2.0, w, h).intersected(bounds)


def _clamp_rect_to_bounds(rect: QRectF, bounds: QRectF, min_size: float) -> QRectF:
    """Clamp *rect* inside *bounds* while enforcing at least *min_size* when possible."""
    if bounds.isEmpty():
        return QRectF()
    eff_min_w = min(min_size, bounds.width())
    eff_min_h = min(min_size, bounds.height())
    r = rect.normalized()
    left = max(bounds.left(), min(r.left(), bounds.right() - eff_min_w))
    top = max(bounds.top(), min(r.top(), bounds.bottom() - eff_min_h))
    right = min(bounds.right(), max(r.right(), left + eff_min_w))
    bottom = min(bounds.bottom(), max(r.bottom(), top + eff_min_h))
    return QRectF(left, top, max(eff_min_w, right - left), max(eff_min_h, bottom - top))


class CropOverlayItem(QGraphicsItem):
    """Interactive crop overlay with dimmed mask, 8 handles, thirds grid, and pixel readout.

    Exposes ``rect()`` and ``setRect()`` for compatibility with code that expects
    a ``QGraphicsRectItem`` crop box.
    """

    def __init__(
        self,
        image_bounds: QRectF,
        crop_rect: QRectF | None = None,
        aspect_ratio: float | None = None,
        parent: QGraphicsItem | None = None,
    ) -> None:
        super().__init__(parent)
        self._image_bounds = QRectF(image_bounds)
        self._aspect_ratio: float | None = aspect_ratio
        self._min_size = min(4.0, max(1.0, min(image_bounds.width(), image_bounds.height())))
        initial = crop_rect if crop_rect is not None else default_crop_rect(image_bounds, aspect_ratio)
        self._crop_rect = _clamp_rect_to_bounds(initial, self._image_bounds, self._min_size)
        self._drag_mode: str | None = None
        self._drag_origin_pos = QPointF()
        self._drag_origin_rect = QRectF()
        self.setZValue(950)

    # ── Compatibility & geometry accessors ────────────────────────────────────

    @property
    def image_bounds(self) -> QRectF:
        return QRectF(self._image_bounds)

    def set_image_bounds(self, bounds: QRectF) -> None:
        self.prepareGeometryChange()
        self._image_bounds = QRectF(bounds)
        self._min_size = min(4.0, max(1.0, min(bounds.width(), bounds.height()))) if not bounds.isEmpty() else 1.0
        self._crop_rect = _clamp_rect_to_bounds(self._crop_rect, self._image_bounds, self._min_size)
        self.update()

    def rect(self) -> QRectF:
        """Return the active crop rectangle in scene/image coordinates."""
        return QRectF(self._crop_rect)

    def setRect(self, rect: QRectF) -> None:
        """Update the crop rectangle, clamped to the image bounds."""
        self.prepareGeometryChange()
        if not self._image_bounds.isEmpty():
            self._crop_rect = _clamp_rect_to_bounds(rect, self._image_bounds, self._min_size)
        else:
            self._crop_rect = rect.normalized()
        self.update()

    @property
    def aspect_ratio(self) -> float | None:
        return self._aspect_ratio

    def set_aspect_ratio(self, ratio: float | None) -> None:
        """Set aspect ratio constraint (width/height) and refit current crop box if active."""
        self._aspect_ratio = ratio if (ratio is not None and ratio > 0) else None
        if self._aspect_ratio is None or self._crop_rect.isEmpty() or self._image_bounds.isEmpty():
            self.update()
            return
        center = self._crop_rect.center()
        w = self._crop_rect.width()
        h = self._crop_rect.height()
        if w / max(1e-3, h) > self._aspect_ratio:
            w = h * self._aspect_ratio
        else:
            h = w / self._aspect_ratio
        # Ensure it fits inside image bounds
        max_w = self._image_bounds.width()
        max_h = self._image_bounds.height()
        if w > max_w:
            w = max_w
            h = w / self._aspect_ratio
        if h > max_h:
            h = max_h
            w = h * self._aspect_ratio
        left = max(self._image_bounds.left(), min(center.x() - w / 2.0, self._image_bounds.right() - w))
        top = max(self._image_bounds.top(), min(center.y() - h / 2.0, self._image_bounds.bottom() - h))
        self.setRect(QRectF(left, top, w, h))

    def dimension_text(self) -> str:
        """Return the live pixel dimension readout string (e.g. '1280 × 720 px')."""
        w = max(0, int(round(self._crop_rect.width())))
        h = max(0, int(round(self._crop_rect.height())))
        return f"{w} × {h} px"

    def handle_positions(self) -> dict[str, QPointF]:
        """Return the 8 handle anchor points in scene/image coordinates."""
        r = self._crop_rect
        cx = r.center().x()
        cy = r.center().y()
        return {
            "tl": r.topLeft(),
            "t": QPointF(cx, r.top()),
            "tr": r.topRight(),
            "r": QPointF(r.right(), cy),
            "br": r.bottomRight(),
            "b": QPointF(cx, r.bottom()),
            "bl": r.bottomLeft(),
            "l": QPointF(r.left(), cy),
        }

    # ── Hit testing & interactive drag ────────────────────────────────────────

    def hit_test(self, scene_pos: QPointF, view_scale: float = 1.0) -> str | None:
        """Return which handle ('tl'..'l'), 'move' (interior), or None (outside) is at *scene_pos*."""
        tol = _HIT_RADIUS_PX / max(0.05, view_scale)
        # Check corners first so they win over edges on small boxes.
        order = ("tl", "tr", "br", "bl", "t", "r", "b", "l")
        handles = self.handle_positions()
        for name in order:
            hp = handles[name]
            if abs(scene_pos.x() - hp.x()) <= tol and abs(scene_pos.y() - hp.y()) <= tol:
                return name
        if self._crop_rect.contains(scene_pos):
            return "move"
        return None

    def begin_drag(self, mode: str, scene_pos: QPointF) -> None:
        self._drag_mode = mode
        self._drag_origin_pos = QPointF(scene_pos)
        self._drag_origin_rect = QRectF(self._crop_rect)

    def update_drag(self, scene_pos: QPointF) -> None:
        if not self._drag_mode or self._image_bounds.isEmpty():
            return
        bounds = self._image_bounds
        orig = self._drag_origin_rect
        mode = self._drag_mode

        if mode == "move":
            dx = scene_pos.x() - self._drag_origin_pos.x()
            dy = scene_pos.y() - self._drag_origin_pos.y()
            new_left = max(bounds.left(), min(orig.left() + dx, bounds.right() - orig.width()))
            new_top = max(bounds.top(), min(orig.top() + dy, bounds.bottom() - orig.height()))
            self.setRect(QRectF(new_left, new_top, orig.width(), orig.height()))
            return

        ratio = self._aspect_ratio
        if ratio is None:
            left, top, right, bottom = orig.left(), orig.top(), orig.right(), orig.bottom()
            if "l" in mode:
                left = max(bounds.left(), min(scene_pos.x(), right - self._min_size))
            if "r" in mode:
                right = min(bounds.right(), max(scene_pos.x(), left + self._min_size))
            if "t" in mode:
                top = max(bounds.top(), min(scene_pos.y(), bottom - self._min_size))
            if "b" in mode:
                bottom = min(bounds.bottom(), max(scene_pos.y(), top + self._min_size))
            self.setRect(QRectF(left, top, right - left, bottom - top))
            return

        # Aspect-ratio-constrained drag
        self._update_aspect_drag(mode, scene_pos, orig, bounds, ratio)

    def _update_aspect_drag(
        self,
        mode: str,
        pos: QPointF,
        orig: QRectF,
        bounds: QRectF,
        ratio: float,
    ) -> None:
        # Clamp cursor inside image bounds first.
        px = max(bounds.left(), min(pos.x(), bounds.right()))
        py = max(bounds.top(), min(pos.y(), bounds.bottom()))

        if mode in ("tl", "tr", "br", "bl"):
            anchor_x = orig.right() if "l" in mode else orig.left()
            anchor_y = orig.bottom() if "t" in mode else orig.top()
            sign_x = -1.0 if "l" in mode else 1.0
            sign_y = -1.0 if "t" in mode else 1.0

            max_w = (anchor_x - bounds.left()) if sign_x < 0 else (bounds.right() - anchor_x)
            max_h = (anchor_y - bounds.top()) if sign_y < 0 else (bounds.bottom() - anchor_y)
            req_w = max(self._min_size, (px - anchor_x) * sign_x)
            req_h = max(self._min_size, (py - anchor_y) * sign_y)

            # Fit to ratio using the tighter dimension
            if req_w / ratio <= req_h:
                w = req_w
                h = w / ratio
            else:
                h = req_h
                w = h * ratio

            if w > max_w:
                w = max_w
                h = w / ratio
            if h > max_h:
                h = max_h
                w = h * ratio

            x2 = anchor_x + sign_x * w
            y2 = anchor_y + sign_y * h
            self.setRect(QRectF(QPointF(anchor_x, anchor_y), QPointF(x2, y2)).normalized())
            return

        if mode in ("l", "r"):
            anchor_x = orig.right() if mode == "l" else orig.left()
            sign_x = -1.0 if mode == "l" else 1.0
            max_w = (anchor_x - bounds.left()) if mode == "l" else (bounds.right() - anchor_x)
            w = max(self._min_size, min((px - anchor_x) * sign_x, max_w))
            h = w / ratio
            if h > bounds.height():
                h = bounds.height()
                w = h * ratio
            cy = orig.center().y()
            top = max(bounds.top(), min(cy - h / 2.0, bounds.bottom() - h))
            left = anchor_x - w if mode == "l" else anchor_x
            self.setRect(QRectF(left, top, w, h))
            return

        if mode in ("t", "b"):
            anchor_y = orig.bottom() if mode == "t" else orig.top()
            sign_y = -1.0 if mode == "t" else 1.0
            max_h = (anchor_y - bounds.top()) if mode == "t" else (bounds.bottom() - anchor_y)
            h = max(self._min_size, min((py - anchor_y) * sign_y, max_h))
            w = h * ratio
            if w > bounds.width():
                w = bounds.width()
                h = w / ratio
            cx = orig.center().x()
            left = max(bounds.left(), min(cx - w / 2.0, bounds.right() - w))
            top = anchor_y - h if mode == "t" else anchor_y
            self.setRect(QRectF(left, top, w, h))

    def end_drag(self) -> None:
        self._drag_mode = None

    @property
    def is_dragging(self) -> bool:
        return self._drag_mode is not None

    # ── Painting ──────────────────────────────────────────────────────────────

    def boundingRect(self) -> QRectF:
        pad = 32.0
        return self._image_bounds.adjusted(-pad, -pad, pad, pad)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        if self._image_bounds.isEmpty():
            return
        painter.save()
        bounds = self._image_bounds
        r = self._crop_rect.intersected(bounds)

        # 1. Dimmed mask outside crop rect (4 non-overlapping rectangles)
        mask_color = QColor(0, 0, 0, 145)
        # Top strip
        if r.top() > bounds.top():
            painter.fillRect(QRectF(bounds.left(), bounds.top(), bounds.width(), r.top() - bounds.top()), mask_color)
        # Bottom strip
        if r.bottom() < bounds.bottom():
            painter.fillRect(QRectF(bounds.left(), r.bottom(), bounds.width(), bounds.bottom() - r.bottom()), mask_color)
        # Left strip
        if r.left() > bounds.left():
            painter.fillRect(QRectF(bounds.left(), r.top(), r.left() - bounds.left(), r.height()), mask_color)
        # Right strip
        if r.right() < bounds.right():
            painter.fillRect(QRectF(r.right(), r.top(), bounds.right() - r.right(), r.height()), mask_color)

        if r.isEmpty():
            painter.restore()
            return

        # 2. Rule-of-thirds grid inside crop rectangle
        grid_pen = QPen(QColor(255, 255, 255, 145), 1.0, Qt.PenStyle.SolidLine)
        grid_pen.setCosmetic(True)
        painter.setPen(grid_pen)
        third_w = r.width() / 3.0
        third_h = r.height() / 3.0
        for i in (1, 2):
            vx = r.left() + third_w * i
            hy = r.top() + third_h * i
            painter.drawLine(QPointF(vx, r.top()), QPointF(vx, r.bottom()))
            painter.drawLine(QPointF(r.left(), hy), QPointF(r.right(), hy))

        # 3. Crisp outer + inner border
        outer_pen = QPen(QColor(0, 0, 0, 180), 2.5)
        outer_pen.setCosmetic(True)
        painter.setPen(outer_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(r)

        border_pen = QPen(QColor(255, 255, 255), 1.5)
        border_pen.setCosmetic(True)
        painter.setPen(border_pen)
        painter.drawRect(r)

        # 4. 8 constant-screen-size handles
        scale = max(0.05, abs(painter.worldTransform().m11()))
        inv = 1.0 / scale
        hs = _HANDLE_PX * inv
        half = hs / 2.0
        handle_pen = QPen(QColor("#0078D7"), 1.5)
        handle_pen.setCosmetic(True)
        painter.setPen(handle_pen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        for hp in self.handle_positions().values():
            painter.drawRect(QRectF(hp.x() - half, hp.y() - half, hs, hs))

        # 5. Live pixel dimension readout badge (screen-space crisp typography)
        label = self.dimension_text()
        painter.save()
        font = QFont()
        font.setPointSize(10)
        font.setBold(True)
        fm = QFontMetricsF(font)
        text_w = fm.horizontalAdvance(label)
        text_h = fm.height()
        pad_x = 8.0
        pad_y = 4.0
        pill_w = text_w + 2.0 * pad_x
        pill_h = text_h + 2.0 * pad_y

        # Place badge inside top-left of crop rect (or above if crop rect is tiny)
        pill_scene_w = pill_w * inv
        pill_scene_h = pill_h * inv
        margin = 6.0 * inv
        if r.width() >= pill_scene_w + 2 * margin and r.height() >= pill_scene_h + 2 * margin:
            bx = r.left() + margin
            by = r.top() + margin
        else:
            bx = max(bounds.left(), min(r.left(), bounds.right() - pill_scene_w))
            by = r.top() - pill_scene_h - margin
            if by < bounds.top():
                by = r.bottom() + margin

        painter.translate(bx, by)
        painter.scale(inv, inv)
        badge_rect = QRectF(0, 0, pill_w, pill_h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(20, 20, 24, 210)))
        painter.drawRoundedRect(badge_rect, 4.0, 4.0)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()

        painter.restore()
