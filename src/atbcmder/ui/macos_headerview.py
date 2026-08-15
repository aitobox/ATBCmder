"""
MacHeaderView and HeaderCursorExpander.

MacHeaderView: minimal QHeaderView subclass (import-compatibility shim).

HeaderCursorExpander: installs on an existing QHeaderView's viewport to widen
the visual resize-cursor feedback zone from Qt's built-in ~4px to ±HIT_PX.

Strategy
--------
Qt's QHeaderViewPrivate processes mouse events in C++ and unconditionally
resets the viewport cursor based on its own narrow zone.  We cannot override
this from Python without breaking sort-on-click or resize behaviour.

Instead, HeaderCursorExpander installs itself as an event filter on the
viewport.  Because event filters are LIFO, ours runs BEFORE Qt's own filter.
We schedule a zero-delay QTimer to run AFTER the current event-dispatch chain
completes.  By the time our timer fires Qt has finished setting its cursor,
and we safely override it for the wider zone — with no interference.

This produces no cursor flicker because Qt coalesces cursor updates: the
operating system reads the final cursor position only after all pending
events (including our deferred override) are processed, before the next
repaint.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QEvent, QObject, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QHeaderView, QWidget, QApplication


class HeaderCursorExpander(QObject):
    """
    Widens the visual resize-cursor zone of a QHeaderView to ±HIT_PX pixels.
    Uses QApplication.setOverrideCursor to bypass QSS style overrides.
    """

    HIT_PX: int = 10

    def __init__(self, header: QHeaderView) -> None:
        super().__init__(header)
        self._hv = header
        self._pending_x: float = -1.0
        self._cursor_overridden = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._apply_cursor)

        header.viewport().installEventFilter(self)

    def eventFilter(self, obj: object, event: QEvent) -> bool:
        etype = event.type()
        if etype in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            try:
                self._pending_x = event.position().x()  # type: ignore[attr-defined]
            except AttributeError:
                self._pending_x = float(event.x())      # type: ignore[attr-defined]
            self._timer.start()
        elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
            # Setting an override cursor often causes the OS to fire a synthetic
            # Leave event. If we don't filter this out, we'll instantly unset the cursor,
            # resulting in a 1-frame flash. Check if the mouse is truly outside.
            global_pos = QCursor.pos()
            local_pos = self._hv.viewport().mapFromGlobal(global_pos)
            if not self._hv.viewport().rect().contains(local_pos):
                self._pending_x = -1.0
                self._timer.start()
        return False

    def _apply_cursor(self) -> None:
        x = self._pending_x
        hv = self._hv
        in_zone = False

        if x >= 0 and not hv.rect().isEmpty():
            for i in range(hv.count()):
                if hv.isSectionHidden(i):
                    continue
                if hv.sectionResizeMode(i) != QHeaderView.ResizeMode.Interactive:
                    continue
                boundary = hv.sectionViewportPosition(i) + hv.sectionSize(i)
                if abs(x - boundary) <= self.HIT_PX:
                    in_zone = True
                    break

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
    """Thin QHeaderView subclass kept for import compatibility only."""

    def __init__(self, orientation: Qt.Orientation,
                 parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
