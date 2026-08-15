"""
Custom macOS HeaderView for QTableView.

Key insight (learnt from v1.4.2 comparison and Qt source study):
- QHeaderView does NOT receive mouse events directly; it intercepts them via
  its own eventFilter installed on viewport().
- Overriding mouseMoveEvent() has no effect on cursor changes because that
  code path is never reached from normal mouse movement over the header.
- Qt's built-in resize zone is only ~4 px wide, which is too narrow.

Solution
--------
Override eventFilter() — after Qt's own processing (super call) has
set the cursor based on its narrow 4-px zone, check our wider 10-px
zone and upgrade to SplitHCursor if applicable.  This leaves all native
drag mechanics completely intact and only widens the cursor-feedback zone.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QEvent, QPoint, QSize
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QHeaderView, QWidget


class MacHeaderView(QHeaderView):
    """
    QHeaderView with:
    • Native column resize (drag) behaviour preserved 100 %
    • ±10 px cursor-feedback zone around section dividers (vs Qt's default ~4 px)
    • Slightly taller header (26 px) to suit the enlarged 14 px base font
    """

    RESIZE_HIT_THRESHOLD: int = 10   # pixels either side of boundary
    HEADER_HEIGHT: int = 26          # minimum header bar height

    def __init__(self, orientation: Qt.Orientation,
                 parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)

    # ------------------------------------------------------------------
    # Height
    # ------------------------------------------------------------------

    def sizeHint(self) -> QSize:  # type: ignore[override]
        sh = super().sizeHint()
        return QSize(sh.width(), max(self.HEADER_HEIGHT, sh.height()))

    def minimumSectionSize(self) -> int:  # type: ignore[override]
        return 20

    # ------------------------------------------------------------------
    # Widen cursor-feedback zone via event filter
    # ------------------------------------------------------------------

    def _section_at_boundary(self, x: int) -> bool:
        """True if x is within RESIZE_HIT_THRESHOLD of any interactive section boundary."""
        for i in range(self.count()):
            if self.isSectionHidden(i):
                continue
            if self.sectionResizeMode(i) != QHeaderView.ResizeMode.Interactive:
                continue
            boundary = self.sectionViewportPosition(i) + self.sectionSize(i)
            if abs(x - boundary) <= self.RESIZE_HIT_THRESHOLD:
                return True
        return False

    def eventFilter(self, obj: object, event: QEvent) -> bool:  # type: ignore[override]
        # Let Qt handle everything first (sort indicator, native resize drag, etc.)
        result = super().eventFilter(obj, event)

        # After Qt is done, widen the cursor-change zone
        if obj is self.viewport() and event.type() == QEvent.Type.MouseMove:
            pos = event.position().toPoint()  # type: ignore[attr-defined]
            if self._section_at_boundary(pos.x()):
                self.viewport().setCursor(QCursor(Qt.CursorShape.SplitHCursor))
            # If NOT near a boundary, Qt has already reset cursor — leave it alone

        return result
