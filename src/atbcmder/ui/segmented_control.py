"""
macOS-style Capsule Segmented Control widget (MacSegmentedControl)
"""
from __future__ import annotations

from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtCore import Qt, Signal, QRectF, QSize, Property, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QMouseEvent, QPalette

class MacSegmentedControl(QWidget):
    """
    A macOS native style capsule segmented control with smooth slide animation.
    """
    selection_changed = Signal(int)

    def __init__(self, items: list[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[str] = list(items) if items is not None else []
        self._current_index: int = 0 if self._items else -1
        self._pill_pos: float = float(max(0, self._current_index))

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(24)

        # Smooth slide animation
        self._anim = QPropertyAnimation(self, b"pill_pos", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_pill_pos(self) -> float:
        return self._pill_pos

    def _set_pill_pos(self, pos: float) -> None:
        self._pill_pos = pos
        self.update()

    pill_pos = Property(float, _get_pill_pos, _set_pill_pos)

    def count(self) -> int:
        return len(self._items)

    def current_index(self) -> int:
        return self._current_index

    def set_current_index(self, index: int, animated: bool = True) -> None:
        if 0 <= index < len(self._items):
            if self._current_index != index:
                self._current_index = index
                if animated and self.isVisible():
                    self._anim.stop()
                    self._anim.setStartValue(self._pill_pos)
                    self._anim.setEndValue(float(index))
                    self._anim.start()
                else:
                    self._pill_pos = float(index)
                    self.update()
                self.selection_changed.emit(index)

    def set_items(self, items: list[str]) -> None:
        self._items = list(items)
        if not self._items:
            self._current_index = -1
            self._pill_pos = 0.0
        elif self._current_index >= len(self._items):
            self._current_index = 0
            self._pill_pos = 0.0
        self.update()

    def sizeHint(self) -> QSize:
        num_items = max(1, len(self._items))
        width = num_items * 64
        return QSize(width, 26)

    def _is_dark_theme(self) -> bool:
        try:
            from ..core.theme_manager import ThemeManager
            if ThemeManager.instance().get_theme() == "dark":
                return True
        except Exception:
            pass
        return self.palette().color(QPalette.ColorRole.Base).lightness() < 128

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect())
        bg_radius = 6.0
        is_dark = self._is_dark_theme()

        # Capsule background
        painter.setPen(Qt.PenStyle.NoPen)
        bg_color = QColor("#2C2C2E" if is_dark else "#E5E5EA")
        painter.setBrush(QBrush(bg_color))
        painter.drawRoundedRect(rect, bg_radius, bg_radius)

        n = len(self._items)
        if n == 0:
            return

        segment_w = rect.width() / n
        h = rect.height()

        # Selected item white/gray active pill with smooth animated interpolation
        if 0 <= self._current_index < n or self._anim.state() == QPropertyAnimation.State.Running:
            pill_padding = 2.0
            pos = max(0.0, min(float(n - 1), self._pill_pos))
            pill_x = rect.x() + pos * segment_w + pill_padding
            pill_y = rect.y() + pill_padding
            pill_w = max(1.0, segment_w - 2 * pill_padding)
            pill_h = max(1.0, h - 2 * pill_padding)
            pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)
            pill_radius = 5.0

            if is_dark:
                border_pen = QPen(QColor(255, 255, 255, 25), 0.75)
                painter.setPen(border_pen)
                painter.setBrush(QBrush(QColor("#636366")))
            else:
                border_pen = QPen(QColor(0, 0, 0, 20), 0.75)
                painter.setPen(border_pen)
                painter.setBrush(QBrush(QColor("#FFFFFF")))

            painter.drawRoundedRect(pill_rect, pill_radius, pill_radius)

        # Draw centered text labels
        font = painter.font()
        font.setPointSize(11)

        active_text_color = QColor("#FFFFFF" if is_dark else "#000000")
        inactive_text_color = QColor("#8E8E93" if is_dark else "#3A3A3C")

        for i, item in enumerate(self._items):
            item_rect = QRectF(rect.x() + i * segment_w, rect.y(), segment_w, h)
            if i == self._current_index:
                font.setWeight(QFont.Weight.Medium)
                painter.setPen(active_text_color)
            else:
                font.setWeight(QFont.Weight.Normal)
                painter.setPen(inactive_text_color)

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
