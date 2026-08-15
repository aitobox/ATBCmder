"""
Custom macOS HeaderView for QTableView with wide, responsive column divider resize hitboxes.
Uses viewport().setCursor() to reliably override Qt's internal cursor management.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QMouseEvent, QCursor
from PySide6.QtWidgets import QHeaderView, QWidget


_SPLIT_H = Qt.CursorShape.SplitHCursor
_ARROW = Qt.CursorShape.ArrowCursor


class MacHeaderView(QHeaderView):
    """
    HeaderView with generous ±10px (20px total) hit zones around column dividers.

    Strategy: use viewport().setCursor() directly — this is immune to Qt's
    internal cursor management that fires inside super().mouseMoveEvent().
    We still call super() for sort-indicator handling, but we always
    re-apply our desired cursor immediately afterwards.
    """

    RESIZE_HIT_THRESHOLD = 10   # ±10 px → 20 px total hit zone
    # Height fraction applied on top of the calculated default
    HEIGHT_FRACTION = 0.67      # reduce to ~2/3 of default height

    def __init__(self, orientation: Qt.Orientation, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self._resizing = False
        self._resize_section = -1
        self._drag_start_x = 0
        self._start_section_size = 0
        self._near_divider = False

    # ------------------------------------------------------------------
    # Height override
    # ------------------------------------------------------------------

    def sectionSizeHint(self, logical_index: int) -> int:  # type: ignore[override]
        base = super().sectionSizeHint(logical_index)
        return base  # rows stay normal; height is set via minimumSectionSize

    def minimumSectionSize(self) -> int:  # type: ignore[override]
        return 18  # pixels - compact header

    # Height of the horizontal header bar itself
    def sizeHint(self):  # type: ignore[override]
        sh = super().sizeHint()
        return sh.__class__(sh.width(), max(18, int(sh.height() * self.HEIGHT_FRACTION)))

    # ------------------------------------------------------------------
    # Resize-zone detection
    # ------------------------------------------------------------------

    def _get_resize_section_at(self, pos: QPoint) -> int:
        """Return section index whose right edge is within RESIZE_HIT_THRESHOLD of pos.x()."""
        x = pos.x()
        for i in range(self.count()):
            if self.isSectionHidden(i):
                continue
            if self.sectionResizeMode(i) != QHeaderView.ResizeMode.Interactive:
                continue
            section_end = self.sectionViewportPosition(i) + self.sectionSize(i)
            if abs(x - section_end) <= self.RESIZE_HIT_THRESHOLD:
                return i
        return -1

    # ------------------------------------------------------------------
    # Cursor helpers — operate on viewport so Qt cannot override us
    # ------------------------------------------------------------------

    def _set_split_cursor(self) -> None:
        self.viewport().setCursor(QCursor(_SPLIT_H))

    def _reset_cursor(self) -> None:
        self.viewport().unsetCursor()

    # ------------------------------------------------------------------
    # Mouse events
    # ------------------------------------------------------------------

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()

        if self._resizing:
            delta = pos.x() - self._drag_start_x
            new_size = max(20, self._start_section_size + delta)
            self.resizeSection(self._resize_section, new_size)
            self._set_split_cursor()
            event.accept()
            return

        sec = self._get_resize_section_at(pos)
        near = sec != -1

        # Let Qt handle sort indicator / section move logic
        super().mouseMoveEvent(event)

        # Re-apply our cursor AFTER super() — Qt changes it, we override back
        if near:
            self._near_divider = True
            self._set_split_cursor()
        else:
            if self._near_divider:
                self._near_divider = False
                self._reset_cursor()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            sec = self._get_resize_section_at(pos)
            if sec != -1:
                self._resizing = True
                self._resize_section = sec
                self._drag_start_x = pos.x()
                self._start_section_size = self.sectionSize(sec)
                self._set_split_cursor()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._resizing and event.button() == Qt.MouseButton.LeftButton:
            self._resizing = False
            self._resize_section = -1
            # Decide which cursor to show based on current position
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            if self._get_resize_section_at(pos) != -1:
                self._set_split_cursor()
            else:
                self._reset_cursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._resizing:
            self._near_divider = False
            self._reset_cursor()
        super().leaveEvent(event)
