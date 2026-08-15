"""
Custom macOS HeaderView for QTableView.

Design principle: keep Qt's native column-resize cursor and drag behaviour
100 % intact (Interactive resize mode handles everything). We only adjust
the visual header height to match the scaled-up font without looking
cramped.

History of failures that led here
----------------------------------
• Overriding mouseMoveEvent and calling setCursor / setOverrideCursor both
  failed: Qt resets the cursor inside its own private mouse-move processing,
  and stack-based overrideCursor calls accumulate and corrupt the stack.
• viewport().setCursor() called *after* super() was still being reset on
  the next timer tick by QHeaderViewPrivate.
• Conclusion: never fight Qt's native resize cursor. Just let it be.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import QHeaderView, QWidget


class MacHeaderView(QHeaderView):
    """
    QHeaderView subclass whose only job is returning a taller sizeHint so
    the header fits the enlarged (14 px) font without looking cramped.

    All column-resize cursor and drag behaviour is provided by Qt's built-in
    Interactive resize mode — we do NOT override any mouse events.
    """

    # Target header height in pixels.  Qt's macOS default with a 14 px font
    # is ~21 px; 26 px gives comfortable padding while staying compact.
    HEADER_HEIGHT: int = 26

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
        # Keep rows un-clipped even if the user drags a column very narrow.
        return 20
