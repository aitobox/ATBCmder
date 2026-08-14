"""
macOS-style Capsule Segmented Control widget (MacSegmentedControl)
"""
from __future__ import annotations

from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtCore import Qt, Signal, QRectF, QSize
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QMouseEvent

class MacSegmentedControl(QWidget):
    """
    A macOS native style capsule segmented control.
    """
    selection_changed = Signal(int)

    def __init__(self, items: list[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[str] = list(items) if items is not None else []
        self._current_index: int = 0 if self._items else -1

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(24)

    def count(self) -> int:
        return len(self._items)

    def current_index(self) -> int:
        return self._current_index

    def set_current_index(self, index: int) -> None:
        if 0 <= index < len(self._items):
            if self._current_index != index:
                self._current_index = index
                self.update()
                self.selection_changed.emit(index)

    def set_items(self, items: list[str]) -> None:
        self._items = list(items)
        if not self._items:
            self._current_index = -1
        elif self._current_index >= len(self._items):
            self._current_index = 0
        self.update()

    def sizeHint(self) -> QSize:
        num_items = max(1, len(self._items))
        width = num_items * 64
        return QSize(width, 26)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect())
        bg_radius = 6.0

        # Capsule background (#E5E5EA)
        painter.setPen(Qt.PenStyle.NoPen)
        bg_color = QColor("#E5E5EA")
        painter.setBrush(QBrush(bg_color))
        painter.drawRoundedRect(rect, bg_radius, bg_radius)

        n = len(self._items)
        if n == 0:
            return

        segment_w = rect.width() / n
        h = rect.height()

        # Selected item white active pill (#FFFFFF) with border-radius: 5px and subtle border/shadow
        if 0 <= self._current_index < n:
            pill_padding = 2.0
            pill_x = rect.x() + self._current_index * segment_w + pill_padding
            pill_y = rect.y() + pill_padding
            pill_w = max(1.0, segment_w - 2 * pill_padding)
            pill_h = max(1.0, h - 2 * pill_padding)
            pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)
            pill_radius = 5.0

            border_pen = QPen(QColor(0, 0, 0, 20), 0.75)
            painter.setPen(border_pen)
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawRoundedRect(pill_rect, pill_radius, pill_radius)

        # Draw centered text labels
        font = painter.font()
        font.setPointSize(11)

        for i, item in enumerate(self._items):
            item_rect = QRectF(rect.x() + i * segment_w, rect.y(), segment_w, h)
            if i == self._current_index:
                font.setWeight(QFont.Weight.Medium)
                painter.setPen(QColor("#000000"))
            else:
                font.setWeight(QFont.Weight.Normal)
                painter.setPen(QColor("#3A3A3C"))

            painter.setFont(font)
            painter.drawText(item_rect, Qt.AlignmentFlag.AlignCenter, item)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.count() > 0:
            pos_x = event.position().x()
            segment_w = self.width() / self.count()
            if segment_w > 0:
                idx = int(pos_x // segment_w)
                idx = max(0, min(self.count() - 1, idx))
                self.set_current_index(idx)
                event.accept()
                return
        super().mousePressEvent(event)
