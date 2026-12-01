"""Adaptive auxiliary toolbar widgets coordinated with the overflow dropdown."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QStyle, QToolBar, QWidget

from .system_tools.status_bar_widget import StatusBarWidget

if TYPE_CHECKING:
    from .overflow_toolbar import OverflowController


class ToolbarLayoutController(QObject):
    """Switch the status widget to compact mode when the toolbar runs out of room.

    With an *overflow* controller the decision is based on every toolbar item,
    including the ones currently listed in the overflow menu, so moving actions in
    and out of the menu cannot flip the status widget back and forth.  After the
    status widget changed its width the overflow controller is asked to refit.
    """

    def __init__(self, toolbar: QToolBar, status_widget: StatusBarWidget,
                 license_widget: QWidget, parent: QObject | None = None,
                 overflow: OverflowController | None = None) -> None:
        super().__init__(parent or toolbar)
        self.toolbar, self.status_widget, self.license_widget = toolbar, status_widget, license_widget
        self.overflow = overflow
        self._updating = False
        self._last_compact: bool | None = None
        toolbar.installEventFilter(self)
        self.update()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.FontChange, QEvent.Type.Show):
            self.update()
        return super().eventFilter(watched, event)

    def update(self) -> None:
        if self._updating:
            return
        self._updating = True
        try:
            target_compact = (
                self._expanded_width() > self.toolbar.width()
                or self.toolbar.fontMetrics().height() > 24
            )
            previous_compact = getattr(self.status_widget, "_compact", self._last_compact)
            self.status_widget.set_compact(target_compact)
            self._last_compact = target_compact
            if previous_compact != target_compact:
                self.status_widget.updateGeometry()
                self.license_widget.updateGeometry()
                if self.overflow is not None:
                    self.overflow.update()
        finally:
            self._updating = False

    def _item_widths(self) -> list[int]:
        if self.overflow is not None:
            widths = []
            for item, width in self.overflow.item_widths():
                if item.widget is self.status_widget and width > 0:
                    width = self.status_widget.expanded_size_hint().width()
                if width > 0:
                    widths.append(width)
            return widths
        widths = []
        for action in self.toolbar.actions():
            if not action.isVisible():
                continue
            widget = self.toolbar.widgetForAction(action)
            if widget is None:
                continue
            if widget is self.status_widget:
                width = self.status_widget.expanded_size_hint().width()
            else:
                width = max(widget.sizeHint().width(), widget.minimumWidth(), 0)
            widths.append(width)
        return widths

    def _expanded_width(self) -> int:
        """Reserve space for every action before expanding the status display."""
        widths = self._item_widths()
        margins = self.toolbar.contentsMargins()
        spacing = self.toolbar.style().pixelMetric(
            QStyle.PixelMetric.PM_ToolBarItemSpacing, None, self.toolbar
        )
        return sum(widths) + max(0, len(widths) - 1) * spacing + margins.left() + margins.right()
