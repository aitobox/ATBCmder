"""
MacHeaderView — intentionally minimal.

All previous attempts to widen the resize-cursor hit zone by overriding
mouseMoveEvent() or eventFilter() broke either the resize cursor or the
click-to-sort feature, because QHeaderView's internal event handling is
tightly coupled to its private implementation.

Current design: this class does NOTHING except exist so that file_panel.py
can keep its import.  The actual horizontal-header height is controlled by
QSS (QHeaderView::section { min-height: 26px; }) in theme_manager.py so
that no Python-level mouse-event overrides are needed.

Native QHeaderView with ResizeMode.Interactive already provides:
  • Correct SplitHCursor when hovering a column boundary (~4 px zone)
  • Click-to-sort on any section
  • Drag-to-resize columns
All of which worked perfectly in v1.4.2 and will continue to work here.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QWidget


class MacHeaderView(QHeaderView):
    """Thin QHeaderView subclass — preserved for import compatibility only."""

    def __init__(self, orientation: Qt.Orientation,
                 parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
