"""
macOS-style Capsule Segmented Control widget (MacSegmentedControl)
"""
from __future__ import annotations

import logging

from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtCore import Qt, Signal, QRectF, QSize, Property, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QMouseEvent, QPalette, QKeyEvent, QFontMetrics

logger = logging.getLogger(__name__)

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
        self.setMinimumHeight(28)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.retranslate_ui()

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
                from ..core.theme_manager import ThemeManager
                self._anim.stop()
                self.retranslate_ui()
                if animated and self.isVisible() and not ThemeManager.instance().appearance().reduce_motion:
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
        self.retranslate_ui()
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        num_items = max(1, len(self._items))
        metrics = QFontMetrics(self.font())
        width = num_items * max(64, max((metrics.horizontalAdvance(item) + 24 for item in self._items), default=64))
        return QSize(width, max(28, metrics.height() + 10))

    def _is_dark_theme(self) -> bool:
        try:
            from ..core.theme_manager import ThemeManager
            if ThemeManager.instance().is_dark():
                return True
        except Exception as exc:  # Theme lookup is cosmetic; fall back to the light palette.
            logger.debug("ThemeManager dark check failed: %s", exc)
        return self.palette().color(QPalette.ColorRole.Base).lightness() < 128

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect())
        bg_radius = 6.0
        is_dark = self._is_dark_theme()
        from ..core.theme_manager import ThemeManager
        tokens = ThemeManager.instance().tokens()

        # Capsule background
        painter.setPen(Qt.PenStyle.NoPen)
        bg_color = QColor(tokens.inactive)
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
                painter.setBrush(QBrush(QColor(tokens.surface)))
            else:
                border_pen = QPen(QColor(0, 0, 0, 20), 0.75)
                painter.setPen(border_pen)
                painter.setBrush(QBrush(QColor(tokens.surface)))

            painter.drawRoundedRect(pill_rect, pill_radius, pill_radius)

        # Draw centered text labels
        font = painter.font()
        font.setPointSize(max(10, self.font().pointSize() - 1))

        active_text_color = QColor(tokens.text)
        inactive_text_color = QColor(tokens.secondary)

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

        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(tokens.focus), 2))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)

    def retranslate_ui(self) -> None:
        """Owners provide translated items through set_items."""
        self.setAccessibleName(" / ".join(self._items))
        self.setAccessibleDescription(self._items[self._current_index] if 0 <= self._current_index < len(self._items) else "")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = -1 if self.layoutDirection() == Qt.LayoutDirection.RightToLeft else 1
        targets = {Qt.Key.Key_Home: 0, Qt.Key.Key_End: self.count() - 1,
                   Qt.Key.Key_Left: self._current_index - step,
                   Qt.Key.Key_Right: self._current_index + step}
        if event.key() in targets and self.count():
            self.set_current_index(max(0, min(self.count() - 1, targets[event.key()])))
            event.accept()
            return
        super().keyPressEvent(event)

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
