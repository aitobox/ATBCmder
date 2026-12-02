"""Interactive vector annotations with selection, movement, resize handles, and undo support.

Provides selectable, movable, and resizable graphics items for Rectangle, Arrow,
Freehand, and Text annotations used by ``ImageCanvas`` and ``ImageEditorDialog``.
"""
from __future__ import annotations

import math
from typing import Any, Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainterPath,
    QPen,
    QTextCursor,
    QTransform,
    QUndoCommand,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsSceneMouseEvent,
    QGraphicsTextItem,
)

GeometryCallback = Callable[[object, tuple[Any, ...], tuple[Any, ...]], None]

_HANDLE_SIZE = 8.0
_MIN_SHAPE_SIZE = 4.0

_HANDLE_CURSORS: dict[str, Qt.CursorShape] = {
    "tl": Qt.CursorShape.SizeFDiagCursor,
    "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor,
    "bl": Qt.CursorShape.SizeBDiagCursor,
    "t": Qt.CursorShape.SizeVerCursor,
    "b": Qt.CursorShape.SizeVerCursor,
    "l": Qt.CursorShape.SizeHorCursor,
    "r": Qt.CursorShape.SizeHorCursor,
    "start": Qt.CursorShape.CrossCursor,
    "end": Qt.CursorShape.CrossCursor,
}


def build_arrow_path(p1: QPointF, p2: QPointF, pen_width: float = 3.0) -> QPainterPath:
    """Build a vector arrow ``QPainterPath`` from *p1* (tail) to *p2* (tip)."""
    path = QPainterPath(p1)
    path.lineTo(p2)
    dx = p2.x() - p1.x()
    dy = p2.y() - p1.y()
    if math.hypot(dx, dy) < 1e-3:
        return path
    angle = math.atan2(dy, dx)
    head_len = max(12.0, pen_width * 4.0)
    arrow_p1 = p2 - QPointF(
        math.cos(angle + math.pi / 6.0) * head_len,
        math.sin(angle + math.pi / 6.0) * head_len,
    )
    arrow_p2 = p2 - QPointF(
        math.cos(angle - math.pi / 6.0) * head_len,
        math.sin(angle - math.pi / 6.0) * head_len,
    )
    path.moveTo(p2)
    path.lineTo(arrow_p1)
    path.moveTo(p2)
    path.lineTo(arrow_p2)
    return path


class AnnotationHandleItem(QGraphicsRectItem):
    """Constant screen-size interactive drag handle attached to an annotation item."""

    def __init__(self, role: str, parent: QGraphicsItem) -> None:
        half = _HANDLE_SIZE / 2.0
        super().__init__(-half, -half, _HANDLE_SIZE, _HANDLE_SIZE, parent)
        self.role = role
        self._before_state: tuple[Any, ...] | None = None
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
        self.setBrush(QBrush(QColor("#FFFFFF")))
        self.setPen(QPen(QColor("#0078D7"), 1.5))
        self.setCursor(_HANDLE_CURSORS.get(role, Qt.CursorShape.SizeAllCursor))
        self.setZValue(1000)
        self.setVisible(False)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            parent = self.parentItem()
            if parent is not None and hasattr(parent, "geometry_state"):
                self._before_state = parent.geometry_state()  # type: ignore[attr-defined]
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        parent = self.parentItem()
        if parent is not None and hasattr(parent, "resize_from_handle"):
            local_pos = parent.mapFromScene(event.scenePos())
            parent.resize_from_handle(self.role, local_pos)  # type: ignore[attr-defined]
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            parent = self.parentItem()
            if (
                parent is not None
                and self._before_state is not None
                and hasattr(parent, "geometry_state")
                and hasattr(parent, "_notify_geometry_changed")
            ):
                after_state = parent.geometry_state()  # type: ignore[attr-defined]
                parent._notify_geometry_changed(self._before_state, after_state)  # type: ignore[attr-defined]
            self._before_state = None
            event.accept()
            return
        super().mouseReleaseEvent(event)


def is_annotation_handle(item: object) -> bool:
    """Return True if *item* is an interactive resize handle child."""
    return isinstance(item, AnnotationHandleItem)


class AnnotationGeometryCommand(QUndoCommand):
    """Undoable move or resize of a vector annotation item."""

    def __init__(
        self,
        item: Any,
        before: tuple[Any, ...],
        after: tuple[Any, ...],
        text: str = "Transform annotation",
    ) -> None:
        super().__init__(text)
        self._item = item
        self._before = before
        self._after = after
        self._applied = False

    def redo(self) -> None:
        if not self._applied:
            self._applied = True
            return
        self._item.restore_geometry_state(self._after)

    def undo(self) -> None:
        self._item.restore_geometry_state(self._before)


def _states_equal(a: tuple[Any, ...], b: tuple[Any, ...]) -> bool:
    if len(a) != len(b):
        return False
    for x, y in zip(a, b, strict=True):
        if isinstance(x, QPointF) and isinstance(y, QPointF):
            if abs(x.x() - y.x()) > 1e-4 or abs(x.y() - y.y()) > 1e-4:
                return False
        elif isinstance(x, QRectF) and isinstance(y, QRectF):
            if (
                abs(x.x() - y.x()) > 1e-4
                or abs(x.y() - y.y()) > 1e-4
                or abs(x.width() - y.width()) > 1e-4
                or abs(x.height() - y.height()) > 1e-4
            ):
                return False
        elif isinstance(x, QFont) and isinstance(y, QFont):
            if x.family() != y.family() or x.pointSize() != y.pointSize():
                return False
        elif x != y:
            return False
    return True


class _HandleHostMixin:
    """Shared interactive flag, handle lifecycle, and move-tracking helpers."""

    _handles: dict[str, AnnotationHandleItem]
    _geometry_callback: GeometryCallback | None
    _drag_start_state: tuple[Any, ...] | None

    def _init_interactive_annotation(
        self,
        handle_roles: tuple[str, ...],
        on_geometry_changed: GeometryCallback | None = None,
    ) -> None:
        self._geometry_callback = on_geometry_changed
        self._drag_start_state = None
        self.setFlags(  # type: ignore[attr-defined]
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self._handles = {role: AnnotationHandleItem(role, self) for role in handle_roles}  # type: ignore[arg-type]
        self.update_handle_positions()

    def set_geometry_callback(self, callback: GeometryCallback | None) -> None:
        self._geometry_callback = callback

    def set_handles_visible(self, visible: bool) -> None:
        for handle in self._handles.values():
            handle.setVisible(visible)

    def update_handle_positions(self) -> None:
        raise NotImplementedError

    def geometry_state(self) -> tuple[Any, ...]:
        raise NotImplementedError

    def restore_geometry_state(self, state: tuple[Any, ...]) -> None:
        raise NotImplementedError

    def _notify_geometry_changed(
        self,
        before: tuple[Any, ...],
        after: tuple[Any, ...],
    ) -> None:
        if _states_equal(before, after):
            return
        if self._geometry_callback is not None:
            self._geometry_callback(self, before, after)

    def _handle_selection_change(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> None:
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            selected = bool(value)
            if selected:
                self.update_handle_positions()
            self.set_handles_visible(selected)


def _resize_rect_by_role(rect: QRectF, role: str, pos: QPointF) -> QRectF:
    """Return a new rect after moving handle *role* to *pos* in local coordinates."""
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    if "l" in role:
        left = min(pos.x(), right - _MIN_SHAPE_SIZE)
    if "r" in role:
        right = max(pos.x(), left + _MIN_SHAPE_SIZE)
    if "t" in role:
        top = min(pos.y(), bottom - _MIN_SHAPE_SIZE)
    if "b" in role:
        bottom = max(pos.y(), top + _MIN_SHAPE_SIZE)
    return QRectF(left, top, max(_MIN_SHAPE_SIZE, right - left), max(_MIN_SHAPE_SIZE, bottom - top))


def _place_box_handles(handles: dict[str, AnnotationHandleItem], r: QRectF) -> None:
    cx = r.center().x()
    cy = r.center().y()
    coords = {
        "tl": r.topLeft(),
        "t": QPointF(cx, r.top()),
        "tr": r.topRight(),
        "r": QPointF(r.right(), cy),
        "br": r.bottomRight(),
        "b": QPointF(cx, r.bottom()),
        "bl": r.bottomLeft(),
        "l": QPointF(r.left(), cy),
    }
    for role, handle in handles.items():
        if role in coords:
            handle.setPos(coords[role])


class ResizableRectAnnotation(_HandleHostMixin, QGraphicsRectItem):
    """Selectable, movable, and 8-handle resizable rectangle annotation."""

    def __init__(
        self,
        rect: QRectF,
        on_geometry_changed: GeometryCallback | None = None,
    ) -> None:
        super().__init__(rect)
        self._init_interactive_annotation(
            ("tl", "t", "tr", "r", "br", "b", "bl", "l"),
            on_geometry_changed=on_geometry_changed,
        )

    def setRect(self, *args: Any) -> None:  # type: ignore[override]
        super().setRect(*args)
        if hasattr(self, "_handles"):
            self.update_handle_positions()

    def update_handle_positions(self) -> None:
        _place_box_handles(self._handles, self.rect())

    def resize_from_handle(self, role: str, local_pos: QPointF) -> None:
        self.setRect(_resize_rect_by_role(self.rect(), role, local_pos))

    def geometry_state(self) -> tuple[Any, ...]:
        return ("rect", QPointF(self.pos()), QRectF(self.rect()))

    def restore_geometry_state(self, state: tuple[Any, ...]) -> None:
        if state and state[0] == "rect":
            self.setPos(state[1])
            self.setRect(state[2])

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        self._handle_selection_change(change, value)
        return super().itemChange(change, value)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_state = self.geometry_state()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_state is not None:
            self._notify_geometry_changed(self._drag_start_state, self.geometry_state())
            self._drag_start_state = None


class ResizableArrowAnnotation(_HandleHostMixin, QGraphicsPathItem):
    """Selectable, movable, and endpoint-resizable arrow annotation."""

    def __init__(
        self,
        p1: QPointF,
        p2: QPointF,
        pen: QPen | None = None,
        on_geometry_changed: GeometryCallback | None = None,
    ) -> None:
        super().__init__()
        self._p1 = QPointF(p1)
        self._p2 = QPointF(p2)
        if pen is not None:
            super().setPen(pen)
        self._rebuild_path()
        self._init_interactive_annotation(("start", "end"), on_geometry_changed=on_geometry_changed)

    @property
    def start_point(self) -> QPointF:
        return QPointF(self._p1)

    @property
    def end_point(self) -> QPointF:
        return QPointF(self._p2)

    def _rebuild_path(self) -> None:
        super().setPath(build_arrow_path(self._p1, self._p2, max(1.0, self.pen().widthF())))
        if hasattr(self, "_handles"):
            self.update_handle_positions()

    def set_endpoints(self, p1: QPointF, p2: QPointF) -> None:
        self._p1 = QPointF(p1)
        self._p2 = QPointF(p2)
        self._rebuild_path()

    def setPen(self, pen: QPen) -> None:  # type: ignore[override]
        super().setPen(pen)
        self._rebuild_path()

    def update_handle_positions(self) -> None:
        self._handles["start"].setPos(self._p1)
        self._handles["end"].setPos(self._p2)

    def resize_from_handle(self, role: str, local_pos: QPointF) -> None:
        if role == "start":
            self._p1 = QPointF(local_pos)
        elif role == "end":
            self._p2 = QPointF(local_pos)
        self._rebuild_path()

    def geometry_state(self) -> tuple[Any, ...]:
        return ("arrow", QPointF(self.pos()), QPointF(self._p1), QPointF(self._p2))

    def restore_geometry_state(self, state: tuple[Any, ...]) -> None:
        if state and state[0] == "arrow":
            self.setPos(state[1])
            self._p1 = QPointF(state[2])
            self._p2 = QPointF(state[3])
            self._rebuild_path()

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        self._handle_selection_change(change, value)
        return super().itemChange(change, value)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_state = self.geometry_state()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_state is not None:
            self._notify_geometry_changed(self._drag_start_state, self.geometry_state())
            self._drag_start_state = None


class ResizableFreehandAnnotation(_HandleHostMixin, QGraphicsPathItem):
    """Selectable, movable, and corner-scalable freehand stroke annotation."""

    def __init__(
        self,
        path: QPainterPath | None = None,
        pen: QPen | None = None,
        on_geometry_changed: GeometryCallback | None = None,
    ) -> None:
        super().__init__()
        if pen is not None:
            super().setPen(pen)
        if path is not None:
            super().setPath(path)
        self._init_interactive_annotation(("tl", "tr", "br", "bl"), on_geometry_changed=on_geometry_changed)

    def setPath(self, path: QPainterPath) -> None:  # type: ignore[override]
        super().setPath(path)
        if hasattr(self, "_handles"):
            self.update_handle_positions()

    def update_handle_positions(self) -> None:
        r = self.path().boundingRect()
        if r.isNull():
            r = QRectF(0, 0, _MIN_SHAPE_SIZE, _MIN_SHAPE_SIZE)
        _place_box_handles(self._handles, r)

    def resize_from_handle(self, role: str, local_pos: QPointF) -> None:
        old_rect = self.path().boundingRect()
        if old_rect.width() < 1e-3 or old_rect.height() < 1e-3:
            return
        new_rect = _resize_rect_by_role(old_rect, role, local_pos)
        sx = new_rect.width() / old_rect.width()
        sy = new_rect.height() / old_rect.height()
        t = QTransform()
        t.translate(new_rect.left(), new_rect.top())
        t.scale(sx, sy)
        t.translate(-old_rect.left(), -old_rect.top())
        self.setPath(t.map(self.path()))

    def geometry_state(self) -> tuple[Any, ...]:
        return ("freehand", QPointF(self.pos()), QPainterPath(self.path()))

    def restore_geometry_state(self, state: tuple[Any, ...]) -> None:
        if state and state[0] == "freehand":
            self.setPos(state[1])
            self.setPath(QPainterPath(state[2]))

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        self._handle_selection_change(change, value)
        return super().itemChange(change, value)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_state = self.geometry_state()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_state is not None:
            self._notify_geometry_changed(self._drag_start_state, self.geometry_state())
            self._drag_start_state = None


class ResizableTextAnnotation(_HandleHostMixin, QGraphicsTextItem):
    """Selectable, movable, inline-editable, and corner-scalable text annotation.

    Single-click selects and drags smoothly; double-click enters text editing
    mode (where Backspace/Delete edits characters without deleting the item).
    Dragging a corner handle scales the font size smoothly.
    """

    def __init__(
        self,
        text: str = "",
        on_geometry_changed: GeometryCallback | None = None,
    ) -> None:
        super().__init__(text)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._init_interactive_annotation(("tl", "tr", "br", "bl"), on_geometry_changed=on_geometry_changed)
        self.document().contentsChanged.connect(self.update_handle_positions)

    def setFont(self, font: QFont) -> None:  # type: ignore[override]
        super().setFont(font)
        if hasattr(self, "_handles"):
            self.update_handle_positions()

    def update_handle_positions(self) -> None:
        _place_box_handles(self._handles, self.boundingRect())

    def enter_edit_mode(self) -> None:
        """Activate inline text editing and place cursor at end."""
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.setTextCursor(cursor)

    def resize_from_handle(self, role: str, local_pos: QPointF) -> None:
        old_rect = self.boundingRect()
        if old_rect.height() < 1e-3:
            return
        new_rect = _resize_rect_by_role(old_rect, role, local_pos)
        ratio = new_rect.height() / old_rect.height()
        cur_pt = max(8, self.font().pointSize() if self.font().pointSize() > 0 else 16)
        new_pt = max(8, min(144, int(round(cur_pt * ratio))))
        if new_pt != cur_pt:
            f = QFont(self.font())
            f.setPointSize(new_pt)
            self.setFont(f)
            cursor = self.textCursor()
            cursor.select(QTextCursor.SelectionType.Document)
            fmt = cursor.charFormat()
            fmt.setFontPointSize(new_pt)
            cursor.mergeCharFormat(fmt)
            cursor.clearSelection()
            self.setTextCursor(cursor)
            self.update_handle_positions()

    def geometry_state(self) -> tuple[Any, ...]:
        return ("text", QPointF(self.pos()), QFont(self.font()))

    def restore_geometry_state(self, state: tuple[Any, ...]) -> None:
        if state and state[0] == "text":
            self.setPos(state[1])
            font = QFont(state[2])
            self.setFont(font)
            cursor = self.textCursor()
            cursor.select(QTextCursor.SelectionType.Document)
            fmt = cursor.charFormat()
            fmt.setFontFamilies([font.family()])
            if font.pointSize() > 0:
                fmt.setFontPointSize(font.pointSize())
            cursor.mergeCharFormat(fmt)
            cursor.clearSelection()
            self.setTextCursor(cursor)
            self.update_handle_positions()

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        self._handle_selection_change(change, value)
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.enter_edit_mode()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def focusOutEvent(self, event: Any) -> None:
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        super().focusOutEvent(event)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and not (self.textInteractionFlags() & Qt.TextInteractionFlag.TextEditable)
        ):
            self._drag_start_state = self.geometry_state()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_state is not None:
            self._notify_geometry_changed(self._drag_start_state, self.geometry_state())
            self._drag_start_state = None


def extract_item_style(item: object) -> dict[str, Any]:
    """Read color, stroke width, font family, and font size from an annotation item."""
    info: dict[str, Any] = {
        "color": None,
        "width": None,
        "font_family": None,
        "font_size": None,
    }
    if isinstance(item, QGraphicsTextItem):
        info["color"] = QColor(item.defaultTextColor())
        font = item.font()
        info["font_family"] = font.family()
        if font.pointSize() > 0:
            info["font_size"] = font.pointSize()
    elif hasattr(item, "pen"):
        pen = item.pen()
        info["color"] = QColor(pen.color())
        info["width"] = max(1, int(round(pen.widthF())))
    return info
