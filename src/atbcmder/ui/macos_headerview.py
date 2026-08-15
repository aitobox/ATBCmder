"""
Custom macOS HeaderView for QTableView with wide, responsive column divider resize hitboxes.
Intercepts Qt's internal cursor management to keep SplitHCursor reliably visible.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QMouseEvent, QCursor
from PySide6.QtWidgets import QHeaderView, QWidget, QApplication


class MacHeaderView(QHeaderView):
    """
    HeaderView with a generous ±10px (20px total) hit zone around column dividers.
    We do NOT call super().mouseMoveEvent() when near a divider so Qt cannot
    reset the cursor back to the default arrow.
    """

    RESIZE_HIT_THRESHOLD = 10  # +/- 10px around boundary (20px total hit zone)

    def __init__(self, orientation: Qt.Orientation, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self._resizing = False
        self._resize_section = -1
        self._drag_start_x = 0
        self._start_section_size = 0

    def _get_resize_section_at(self, pos: QPoint) -> int:
        """Return section index whose right edge is within RESIZE_HIT_THRESHOLD of pos.x()."""
        x = pos.x()
        count = self.count()
        for i in range(count):
            if self.isSectionHidden(i):
                continue
            section_end = self.sectionViewportPosition(i) + self.sectionSize(i)
            if abs(x - section_end) <= self.RESIZE_HIT_THRESHOLD:
                if self.sectionResizeMode(i) == QHeaderView.ResizeMode.Interactive:
                    return i
        return -1

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()

        if self._resizing:
            delta = pos.x() - self._drag_start_x
            new_size = max(20, self._start_section_size + delta)
            self.resizeSection(self._resize_section, new_size)
            # Keep override cursor during drag
            QApplication.setOverrideCursor(Qt.CursorShape.SplitHCursor)
            event.accept()
            return

        sec = self._get_resize_section_at(pos)
        if sec != -1:
            # Force override cursor - this beats any Qt internal cursor reset
            QApplication.setOverrideCursor(Qt.CursorShape.SplitHCursor)
            event.accept()
            # Do NOT call super() here - Qt would reset the cursor immediately
        else:
            QApplication.restoreOverrideCursor()
            super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            sec = self._get_resize_section_at(pos)
            if sec != -1:
                self._resizing = True
                self._resize_section = sec
                self._drag_start_x = pos.x()
                self._start_section_size = self.sectionSize(sec)
                QApplication.setOverrideCursor(Qt.CursorShape.SplitHCursor)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._resizing and event.button() == Qt.MouseButton.LeftButton:
            self._resizing = False
            self._resize_section = -1
            QApplication.restoreOverrideCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._resizing:
            QApplication.restoreOverrideCursor()
        super().leaveEvent(event)
