"""Adaptive auxiliary toolbar widgets using Qt's own action layout."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QToolBar, QWidget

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
            self.status_widget.set_compact(self.toolbar.window().width() < 1200 or self.toolbar.fontMetrics().height() > 24)
            self.status_widget.updateGeometry()
            self.license_widget.updateGeometry()
        finally:
            self._updating = False
