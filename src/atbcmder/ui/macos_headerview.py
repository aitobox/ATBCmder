"""
MacHeaderView and HeaderCursorExpander.

Because the `stylish` theme applies QSS to QTableView and QHeaderView, Qt
forces `QStyleSheetStyle` as the drawing engine. This engine notoriously 
interferes with QHeaderView's native resize-handle hit-testing and aggressively
resets the cursor to ArrowCursor on every HoverMove event, breaking the SplitHCursor.

Since traditional event filters are easily defeated by QStyleSheetStyle's synthetic
Hover events and synthetic Leave events (which cause the cursor to flash), we use a
robust polling approach: HeaderCursorExpander checks QCursor.pos() at 20fps.
If the mouse is visually near a section boundary, it uses QApplication.setOverrideCursor()
to bypass all widget-level QSS logic.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QObject, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QHeaderView, QWidget, QApplication


class HeaderCursorExpander(QObject):
    """
    Widens the visual resize-cursor zone of a QHeaderView to ±HIT_PX pixels
    using a robust polling timer to defeat QSS cursor overrides.
    """

    HIT_PX: int = 10

    def __init__(self, header: QHeaderView) -> None:
        super().__init__(header)
        self._hv = header
        self._cursor_overridden = False

        self._timer = QTimer(self)
        self._timer.setInterval(50)  # 20 fps
        self._timer.timeout.connect(self._check_cursor)
        self._timer.start()

    def _check_cursor(self) -> None:
        # Avoid checking if the app isn't active or header is destroyed
        if not self._hv.isVisible():
            if self._cursor_overridden:
                QApplication.restoreOverrideCursor()
                self._cursor_overridden = False
            return

        viewport = self._hv.viewport()
        global_pos = QCursor.pos()
        local_pos = viewport.mapFromGlobal(global_pos)

        in_zone = False
        if viewport.rect().contains(local_pos):
            x = local_pos.x()
            for i in range(self._hv.count()):
                if self._hv.isSectionHidden(i):
                    continue
                if self._hv.sectionResizeMode(i) != QHeaderView.ResizeMode.Interactive:
                    continue
                boundary = self._hv.sectionViewportPosition(i) + self._hv.sectionSize(i)
                if abs(x - boundary) <= self.HIT_PX:
                    in_zone = True
                    break

        # Check mouse buttons: if left button is held (dragging), Qt naturally sets the
        # cursor, or we should leave it alone.
        buttons = QApplication.mouseButtons()
        if buttons != Qt.MouseButton.NoButton:
            # If dragging, don't interfere. If we overrode it before drag, let it be.
            return

        if in_zone and not self._cursor_overridden:
            QApplication.setOverrideCursor(Qt.CursorShape.SplitHCursor)
            self._cursor_overridden = True
        elif not in_zone and self._cursor_overridden:
            QApplication.restoreOverrideCursor()
            self._cursor_overridden = False

    def __del__(self) -> None:
        if self._cursor_overridden:
            QApplication.restoreOverrideCursor()


class MacHeaderView(QHeaderView):
    """Thin subclass kept for import compatibility."""
    def __init__(self, orientation: Qt.Orientation, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
