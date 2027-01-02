"""Two pictures next to each other, or one over the other behind a movable curtain.

Both share zoom and position. Pictures of different size are shown at the same height, so
that a reduced copy can be compared with its original.
"""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space

MAX_ZOOM = 64.0
_HANDLE = 14
_GRAB = 8
#: Smallest side of the reduced copies that are drawn when a picture is shown small.
_MIN_LEVEL = 256


def reduced_copies(image: QImage) -> list[QImage]:
    """*image* and copies of half the size each, so that painting a large picture stays fast."""
    levels = [image]
    while min(levels[-1].width(), levels[-1].height()) >= 2 * _MIN_LEVEL:
        last = levels[-1]
        levels.append(last.scaled(
            QSize(last.width() // 2, last.height() // 2),
            Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
    return levels


class CompareCanvas(QWidget):
    """Paints both pictures. Positions are kept relative to the picture's height."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._levels: list[list[QPixmap]] = [[], []]
        self.split = True
        self.zoom = 1.0
        #: The point of the pictures in the middle of each pane, in picture heights.
        self.center = QPointF(0.5, 0.5)
        self.curtain = 0.5
        self._drag: Optional[QPointF] = None
        self._moves_curtain = False
        self.setMouseTracking(True)
        self.setMinimumSize(80, 80)

    # -- content -----------------------------------------------------------

    def set_picture(self, side: int, levels: list[QImage]) -> None:
        self._levels[side] = [QPixmap.fromImage(level) for level in levels]
        if side == 0:
            self.fit()
        self.update()

    def clear(self) -> None:
        self._levels = [[], []]
        self.update()

    def set_split(self, split: bool) -> None:
        self.split = split
        self.update()

    def swap(self) -> None:
        self._levels.reverse()
        self.update()

    # -- geometry ----------------------------------------------------------

    def _aspect(self, side: int) -> float:
        levels = self._levels[side]
        return levels[0].width() / levels[0].height() if levels else 1.0

    def panes(self) -> list[QRectF]:
        """Where each picture may be painted."""
        whole = QRectF(self.rect())
        if self.split:
            return [whole, whole]
        half = (whole.width() - 1) / 2
        return [QRectF(0, 0, half, whole.height()), QRectF(half + 1, 0, half, whole.height())]

    def _height(self) -> float:
        """Height of the pictures on screen; at zoom 1 the wider one just fits."""
        pane = self.panes()[0]
        widest = max((self._aspect(side) for side in (0, 1) if self._levels[side]), default=1.0)
        return max(1.0, min(pane.height(), pane.width() / widest)) * self.zoom

    def picture_rect(self, side: int) -> QRectF:
        pane, height, aspect = self.panes()[side], self._height(), self._aspect(side)
        # Pictures of another shape share their middle.
        shift = (self._aspect(0) - aspect) / 2
        return QRectF(
            pane.center().x() + (shift - self.center.x()) * height, pane.center().y() - self.center.y() * height,
            aspect * height, height)

    def fit(self) -> None:
        self.zoom = 1.0
        self.center = QPointF(self._aspect(0) / 2, 0.5)
        self.update()

    def set_zoom(self, zoom: float, anchor: Optional[QPointF] = None) -> None:
        """Zoom while the point under *anchor* stays where it is."""
        pane = self.panes()[0]
        if anchor is not None and not self.split and anchor.x() > pane.right():
            anchor = QPointF(anchor.x() - pane.width() - 1, anchor.y())
        offset = (anchor - pane.center()) if anchor is not None else QPointF()
        before = self._height()
        self.zoom = max(0.2, min(MAX_ZOOM, zoom))
        after = self._height()
        self.center += offset * (1 / before - 1 / after)
        self._keep_in_reach()
        self.update()

    def _keep_in_reach(self) -> None:
        self.center = QPointF(
            max(0.0, min(self._aspect(0), self.center.x())), max(0.0, min(1.0, self.center.y())))

    # -- painting ----------------------------------------------------------

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        line = self.curtain * self.width()
        for side, pane in enumerate(self.panes()):
            if not self._levels[side]:
                continue
            clip = QRectF(pane)
            if self.split:
                clip = QRectF(0, 0, line, self.height()) if side == 0 else QRectF(line, 0, self.width() - line, self.height())
            painter.setClipRect(clip)
            rect = self.picture_rect(side)
            physical = rect.height() * self.devicePixelRatioF()
            level = next(
                (item for item in reversed(self._levels[side]) if item.height() >= physical), self._levels[side][0])
            # Show the pixels themselves once they are large enough to tell apart.
            painter.setRenderHint(
                QPainter.RenderHint.SmoothPixmapTransform, rect.height() < 4 * self._levels[side][0].height())
            painter.drawPixmap(rect, level, QRectF(level.rect()))
        painter.setClipping(False)
        accent = QColor(ThemeManager.instance().tokens().accent)
        if self.split:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(Qt.GlobalColor.white, 2))
            painter.drawLine(QPointF(line, 0), QPointF(line, self.height()))
            painter.setBrush(accent)
            painter.drawEllipse(QPointF(line, self.height() / 2), _HANDLE, _HANDLE)
            for way in (-1, 1):
                tip = QPointF(line + way * 8, self.height() / 2)
                painter.drawLine(tip, tip + QPointF(-way * 4, -4))
                painter.drawLine(tip, tip + QPointF(-way * 4, 4))
        else:
            painter.fillRect(QRectF(self.panes()[0].right(), 0, 1, self.height()), accent)

    # -- mouse -------------------------------------------------------------

    def _on_curtain(self, position: QPointF) -> bool:
        reach = _HANDLE if abs(position.y() - self.height() / 2) <= _HANDLE else _GRAB
        return self.split and abs(position.x() - self.curtain * self.width()) <= reach

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._drag = event.position()
        self._moves_curtain = self._on_curtain(event.position())
        if not self._moves_curtain:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        position = event.position()
        if self._drag is None:
            on_curtain = self._on_curtain(position)
            self.setCursor(Qt.CursorShape.SplitHCursor if on_curtain else Qt.CursorShape.OpenHandCursor)
            return
        if self._moves_curtain:
            self.curtain = max(0.0, min(1.0, position.x() / max(1, self.width())))
        else:
            self.center -= (position - self._drag) * (1 / self._height())
            self._keep_in_reach()
            self._drag = position
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:
        self.fit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if delta := event.angleDelta().y():
            self.set_zoom(self.zoom * (1.15 if delta > 0 else 1 / 1.15), event.position())
        event.accept()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.NativeGesture:
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:  # type: ignore[attr-defined]
                factor = max(0.5, min(2.0, 1.0 + float(event.value())))  # type: ignore[attr-defined]
                self.set_zoom(self.zoom * factor, event.position())  # type: ignore[attr-defined]
                return True
        return super().event(event)


class ImageComparison(QWidget):
    """The canvas with the names of both pictures and the choice of layout."""

    close_requested = Signal()
    choose_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.bar = QWidget(self)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(*insets("sm", "xs"))
        row.setSpacing(space("xs"))
        self.names = [QLabel(self.bar), QLabel(self.bar)]
        self.names[1].setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for label in self.names:
            label.setMinimumWidth(20)
        self.btn_split = QPushButton(self.bar)
        self.btn_sides = QPushButton(self.bar)
        self._modes = QButtonGroup(self)
        for button in (self.btn_split, self.btn_sides):
            button.setCheckable(True)
            self._modes.addButton(button)
        self.btn_split.setChecked(True)
        self.btn_choose = QPushButton(self.bar)
        self.btn_close = QPushButton(self.bar)
        row.addWidget(self.names[0], 1)
        for button in (self.btn_split, self.btn_sides, self.btn_choose, self.btn_close):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            row.addWidget(button)
        row.addWidget(self.names[1], 1)
        layout.addWidget(self.bar)
        self.canvas = CompareCanvas(self)
        layout.addWidget(self.canvas, 1)

        self.btn_split.toggled.connect(self.canvas.set_split)
        self.btn_choose.clicked.connect(self.choose_requested)
        self.btn_close.clicked.connect(self.close_requested)
        self._paths = ["", ""]
        self._messages = ["", ""]
        self.retranslate_ui()

    def set_picture(self, side: int, filepath: str, levels: list[QImage]) -> None:
        size = levels[0].size()
        self._paths[side] = filepath
        self._messages[side] = f"{size.width()} × {size.height()}"
        self.canvas.set_picture(side, levels)
        self._show_names()

    def set_message(self, side: int, filepath: str, message: str) -> None:
        """Say why there is no picture (yet)."""
        self._paths[side] = filepath
        self._messages[side] = message
        self.canvas.set_picture(side, [])
        self._show_names()

    def clear(self) -> None:
        self._paths = ["", ""]
        self._messages = ["", ""]
        self.canvas.clear()
        self._show_names()

    def _show_names(self) -> None:
        for label, path, message in zip(self.names, self._paths, self._messages, strict=True):
            text = "  ·  ".join(part for part in (os.path.basename(path), message) if part)
            label.setText(label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, max(20, label.width())))
            label.setToolTip(path)
            label.setAccessibleName(text)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._show_names()

    def retranslate_ui(self) -> None:
        self.btn_split.setText(tr("Split"))
        self.btn_sides.setText(tr("Side by Side"))
        self.btn_choose.setText(tr("Browse..."))
        self.btn_close.setText(tr("Close"))
