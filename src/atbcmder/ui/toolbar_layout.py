"""Adaptive auxiliary toolbar widgets using Qt's own action layout."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QStyle, QToolBar, QWidget

from .system_tools.status_bar_widget import StatusBarWidget


class ToolbarLayoutController(QObject):
    def __init__(self, toolbar: QToolBar, status_widget: StatusBarWidget,
                 license_widget: QWidget, parent: QObject | None = None) -> None:
        super().__init__(parent or toolbar)
        self.toolbar, self.status_widget, self.license_widget = toolbar, status_widget, license_widget
        self._updating = False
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
            self.status_widget.set_compact(
                self._expanded_width() > self.toolbar.width()
                or self.toolbar.fontMetrics().height() > 24
            )
            self.status_widget.updateGeometry()
            self.license_widget.updateGeometry()
        finally:
            self._updating = False

    def _expanded_width(self) -> int:
        """Reserve space for every action before expanding the status display."""
        widths: list[int] = []
        for action in self.toolbar.actions():
            if not action.isVisible():
                continue
            widget = self.toolbar.widgetForAction(action)
            if widget is None:
                continue
            # Native overflow hides widgets, but their actions still need space.
            if widget is self.status_widget:
                width = self.status_widget.container.sizeHint().width()
            else:
                width = max(widget.sizeHint().width(), widget.minimumWidth(), 0)
            widths.append(width)
        margins = self.toolbar.contentsMargins()
        spacing = self.toolbar.style().pixelMetric(
            QStyle.PixelMetric.PM_ToolBarItemSpacing, None, self.toolbar
        )
        return sum(widths) + max(0, len(widths) - 1) * spacing + margins.left() + margins.right()
