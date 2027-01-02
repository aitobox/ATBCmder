"""MeshView — a wireframe that can be turned with the mouse or the arrow keys, drawn with QPainter."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QLineF, QPointF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QWheelEvent
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    import numpy as np

#: Edges drawn while the model is being turned; the rest follow when it stands still.
MOVING_EDGES = 12_000
STEP = math.radians(10)
MIN_ZOOM, MAX_ZOOM = 0.2, 50.0
#: Turn around the vertical axis and tilt towards the viewer, for a model whose Z axis points up.
VIEWS = {"front": (0.0, 0.0), "side": (-math.pi / 2, 0.0), "top": (0.0, math.pi / 2), "free": (-0.6, 0.45)}


class MeshView(QWidget):
    """Shows the edges of a model without perspective."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._edges: Any = None
        self._y_up = False
        self.turn, self.tilt = VIEWS["free"]
        self.zoom = 1.0
        self.offset = QPointF()
        self._dragged_from: Optional[QPointF] = None
        self._moving = False
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(150)
        self._settle.timeout.connect(self._draw_all)
        self._line, self._background = QColor(), QColor()

    def sizeHint(self) -> QSize:
        return QSize(480, 400)

    def set_colors(self, line: str, background: str) -> None:
        self._line, self._background = QColor(line), QColor(background)
        self.update()

    def set_edges(self, edges: Any, *, y_up: bool = False, keep_view: bool = False) -> None:
        """Show *edges*, an (n, 2, 3) array with a radius of 1; *y_up* is the custom of glTF and OBJ."""
        self._edges, self._y_up = edges, y_up
        if keep_view:
            self.update()
        else:
            self.show_view("free")

    def show_view(self, name: str) -> None:
        self.turn, self.tilt = VIEWS[name]
        self.zoom, self.offset = 1.0, QPointF()
        self.update()

    def rotate(self, turn: float, tilt: float) -> None:
        self.turn = math.remainder(self.turn + turn, 2 * math.pi)
        self.tilt = max(-math.pi / 2, min(math.pi / 2, self.tilt + tilt))
        self._start_moving()

    def zoom_by(self, factor: float) -> None:
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, self.zoom * factor))
        self._start_moving()

    def _start_moving(self) -> None:
        self._moving = True
        self._settle.start()
        self.update()

    def _draw_all(self) -> None:
        self._moving = False
        self.update()

    # -- drawing -----------------------------------------------------------

    def projected(self, edges: "np.ndarray") -> "np.ndarray":
        """Widget coordinates of *edges* as rows of x1, y1, x2, y2."""
        import numpy as np

        sin_turn, cos_turn = math.sin(self.turn), math.cos(self.turn)
        sin_tilt, cos_tilt = math.sin(self.tilt), math.cos(self.tilt)
        # Right and up on the screen, in the coordinates of a model whose Z axis points up.
        screen = np.array([
            [cos_turn, sin_turn, 0.0],
            [-sin_turn * sin_tilt, cos_turn * sin_tilt, cos_tilt]])
        if self._y_up:
            screen = np.stack((screen[:, 0], screen[:, 2], -screen[:, 1]), axis=1)
        scale = min(self.width(), self.height()) * 0.46 * self.zoom
        flat = edges.reshape(-1, 3) @ screen.T * (scale, -scale)
        flat += (self.width() / 2 + self.offset.x(), self.height() / 2 + self.offset.y())
        return flat.reshape(-1, 4)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._background)
        edges = self._edges
        if edges is None or not len(edges):
            return
        if self._moving and len(edges) > MOVING_EDGES:
            edges = edges[:: -(-len(edges) // MOVING_EDGES)]
        dense = len(edges) > 5_000
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, not dense)
        color = QColor(self._line)
        color.setAlphaF(0.45 if dense else 0.85)
        painter.setPen(QPen(color, 0))
        painter.drawLines([QLineF(*line) for line in self.projected(edges).tolist()])

    # -- input -------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._dragged_from = event.position()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragged_from is None:
            return
        moved = event.position() - self._dragged_from
        self._dragged_from = event.position()
        if event.buttons() & Qt.MouseButton.LeftButton and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.rotate(-moved.x() * 0.01, moved.y() * 0.01)
        else:
            self.offset += moved
            self._start_moving()

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._dragged_from = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:
        self.show_view("free")

    def wheelEvent(self, event: QWheelEvent) -> None:
        self.zoom_by(1.0015 ** event.angleDelta().y())
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        turns = {
            Qt.Key.Key_Left: (STEP, 0.0), Qt.Key.Key_Right: (-STEP, 0.0),
            Qt.Key.Key_Up: (0.0, -STEP), Qt.Key.Key_Down: (0.0, STEP)}
        step = turns.get(Qt.Key(event.key()))
        if step is None or event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            super().keyPressEvent(event)
            return
        self.rotate(*step)
