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
from PySide6.QtWidgets import QHeaderView, QWidget


class HeaderCursorExpander(QObject):
    """
    Widens the visual resize-cursor zone of a QHeaderView to ±HIT_PX pixels.

    Usage::

        expander = HeaderCursorExpander(table.horizontalHeader())
        # Keep a reference so it isn't garbage-collected.
        # HeaderCursorExpander parents itself to the header automatically.
    """

    HIT_PX: int = 10  # pixels either side of section boundary

    def __init__(self, header: QHeaderView) -> None:
        super().__init__(header)   # header owns us → lifetime managed
        self._hv = header
        self._pending_x: float = -1.0

        # Zero-delay single-shot timer: fires after current event-dispatch
        # chain finishes but before the next screen repaint.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._apply_cursor)

        header.viewport().installEventFilter(self)

    # ------------------------------------------------------------------

    def eventFilter(self, obj: object, event: QEvent) -> bool:
        etype = event.type()
        if etype == QEvent.Type.MouseMove:
            try:
                self._pending_x = event.position().x()  # type: ignore[attr-defined]
            except AttributeError:
                self._pending_x = float(event.x())      # type: ignore[attr-defined]
            self._timer.start()   # (re)start; fires after Qt processes event
        elif etype == QEvent.Type.Leave:
            self._timer.stop()
        return False  # never consume events — Qt handles everything natively

    def _apply_cursor(self) -> None:
        x = self._pending_x
        if x < 0:
            return
        hv = self._hv
        for i in range(hv.count()):
            if hv.isSectionHidden(i):
                continue
            if hv.sectionResizeMode(i) != QHeaderView.ResizeMode.Interactive:
                continue
            boundary = hv.sectionViewportPosition(i) + hv.sectionSize(i)
            if abs(x - boundary) <= self.HIT_PX:
                hv.viewport().setCursor(QCursor(Qt.CursorShape.SplitHCursor))
                return
        # Not near any boundary: restore to inherited/default cursor
        hv.viewport().unsetCursor()


class MacHeaderView(QHeaderView):
    """Thin QHeaderView subclass kept for import compatibility only."""

    def __init__(self, orientation: Qt.Orientation,
                 parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
