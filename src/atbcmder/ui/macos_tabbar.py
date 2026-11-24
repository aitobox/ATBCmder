"""Custom macOS Finder / Chrome style TabBar widget."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QRect, QSize, QEvent
from PySide6.QtGui import QPainter, QPainterPath, QColor, QFontMetrics, QMouseEvent, QPen, QBrush, QPaintEvent
from PySide6.QtWidgets import QTabBar, QWidget

logger = logging.getLogger(__name__)


class MacNativeTabBar(QTabBar):
    """Custom TabBar with rounded tabs, hover close buttons, and macOS styling."""
    
    TAB_HEIGHT = 28
    MIN_TAB_WIDTH = 80
    MAX_TAB_WIDTH = 200
    CORNER_RADIUS = 6

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setDrawBase(False)
        self._hovered_tab = -1
        self._close_hovered = False

    def tabSizeHint(self, index: int) -> QSize:
        base_size = super().tabSizeHint(index)
        w = max(self.MIN_TAB_WIDTH, min(self.MAX_TAB_WIDTH, base_size.width() + 20))
        return QSize(w, self.TAB_HEIGHT)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        idx = self.tabAt(pos)
        if idx != self._hovered_tab:
            self._hovered_tab = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if self._hovered_tab != -1:
            self._hovered_tab = -1
            self.update()
        super().leaveEvent(event)

    def _is_dark_theme(self) -> bool:
        try:
            from ..core.theme_manager import ThemeManager
            if ThemeManager.instance().is_dark():
                return True
        except Exception as exc:
            logger.debug("ThemeManager dark check failed: %s", exc)
        return self.palette().color(self.backgroundRole()).lightness() < 128

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        is_dark = self._is_dark_theme()
        line_color = QColor("#3A3A3C" if is_dark else "#C8C8C8")

        # Draw bottom separator line
        rect = self.rect()
        painter.setPen(QPen(line_color, 1))
        painter.drawLine(0, rect.height() - 1, rect.width(), rect.height() - 1)

        count = self.count()
        current_idx = self.currentIndex()

        # Draw inactive tabs first, then active tab on top
        for i in range(count):
            if i != current_idx:
                self._draw_tab(painter, i, is_active=False, is_dark=is_dark)

        if current_idx >= 0 and current_idx < count:
            self._draw_tab(painter, current_idx, is_active=True, is_dark=is_dark)

    def _draw_tab(self, painter: QPainter, index: int, is_active: bool, is_dark: bool = False) -> None:
        rect = self.tabRect(index)
        if not rect.isValid():
            return

        is_hovered = (index == self._hovered_tab)

        # Background color
        if is_dark:
            if is_active:
                bg_color = QColor("#3A3A3C")
            elif is_hovered:
                bg_color = QColor("#2C2C2E")
            else:
                bg_color = QColor("#1C1C1E")
            border_color = QColor("#48484A")
            active_line_color = QColor("#3A3A3C")
            text_color = QColor("#FFFFFF") if is_active else QColor("#8E8E93")
        else:
            if is_active:
                bg_color = QColor("#FFFFFF")
            elif is_hovered:
                bg_color = QColor("#E0E0E0")
            else:
                bg_color = QColor("#EBEBEB")
            border_color = QColor("#C8C8C8")
            active_line_color = QColor("#FFFFFF")
            text_color = QColor("#1A1A1A") if is_active else QColor("#555555")

        # Rounded top corners path
        path = QPainterPath()
        r = self.CORNER_RADIUS
        x, y, w, h = rect.x(), rect.y() + 2, rect.width(), rect.height() - 2
        
        path.moveTo(x, y + h)
        path.lineTo(x, y + r)
        path.quadTo(x, y, x + r, y)
        path.lineTo(x + w - r, y)
        path.quadTo(x + w, y, x + w, y + r)
        path.lineTo(x + w, y + h)

        painter.fillPath(path, QBrush(bg_color))
        painter.setPen(QPen(border_color, 1))
        painter.drawPath(path)

        # Active tab erases the bottom line
        if is_active:
            painter.setPen(QPen(active_line_color, 2))
            painter.drawLine(x + 1, rect.height() - 1, x + w - 1, rect.height() - 1)

        # Draw text
        text = self.tabText(index)
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(text, Qt.TextElideMode.ElideRight, w - 24)

        painter.setPen(text_color)
        text_rect = QRect(x + 8, y, w - 24, h)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
