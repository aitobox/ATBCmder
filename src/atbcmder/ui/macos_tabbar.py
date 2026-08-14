"""Custom macOS Finder / Chrome style TabBar widget."""
from __future__ import annotations

from PySide6.QtCore import Qt, QRect, QSize, Signal, QPoint, QEvent
from PySide6.QtGui import QPainter, QPainterPath, QColor, QFontMetrics, QMouseEvent, QPen, QBrush, QPaintEvent
from PySide6.QtWidgets import QTabBar, QWidget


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

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Draw bottom separator line
        rect = self.rect()
        painter.setPen(QPen(QColor("#C8C8C8"), 1))
        painter.drawLine(0, rect.height() - 1, rect.width(), rect.height() - 1)

        count = self.count()
        current_idx = self.currentIndex()

        # Draw inactive tabs first, then active tab on top
        for i in range(count):
            if i != current_idx:
                self._draw_tab(painter, i, is_active=False)

        if current_idx >= 0 and current_idx < count:
            self._draw_tab(painter, current_idx, is_active=True)

    def _draw_tab(self, painter: QPainter, index: int, is_active: bool) -> None:
        rect = self.tabRect(index)
        if not rect.isValid():
            return

        is_hovered = (index == self._hovered_tab)

        # Background color
        if is_active:
            bg_color = QColor("#FFFFFF")
        elif is_hovered:
            bg_color = QColor("#E0E0E0")
        else:
            bg_color = QColor("#EBEBEB")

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
        painter.setPen(QPen(QColor("#C8C8C8"), 1))
        painter.drawPath(path)

        # Active tab erases the bottom line
        if is_active:
            painter.setPen(QPen(QColor("#FFFFFF"), 2))
            painter.drawLine(x + 1, rect.height() - 1, x + w - 1, rect.height() - 1)

        # Draw text
        text = self.tabText(index)
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(text, Qt.TextElideMode.ElideRight, w - 24)

        text_color = QColor("#1A1A1A") if is_active else QColor("#555555")
        painter.setPen(text_color)
        text_rect = QRect(x + 8, y, w - 24, h)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
