"""Container backends for the responsive toolbar overflow controller.

``ToolBarBackend`` drives a ``QToolBar``: overflowing actions are removed from the
toolbar and re-inserted at their original position later.  ``QAction.setVisible``
is deliberately never used because toolbar actions are usually shared with menus.

``RowBackend`` drives a widget whose layout is a horizontal ``QBoxLayout``:
overflowing widgets are hidden and remembered, so widgets the caller hid on
purpose are never shown again by the controller.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QBoxLayout, QStyle, QToolBar, QWidget, QWidgetAction
from shiboken6 import invalidate, isValid

from .overflow_items import ItemKind, OverflowItem, classify_widget


def _hint_width(widget: QWidget) -> int:
    return max(widget.sizeHint().width(), widget.minimumWidth(), 0)


class ToolBarBackend:
    """Hide overflowing ``QToolBar`` actions by removing and re-inserting them."""

    def __init__(self, toolbar: QToolBar, chevron: QWidget, pinned: set[int]) -> None:
        self.toolbar = toolbar
        self.chevron_action = QWidgetAction(toolbar)
        self.chevron_action.setDefaultWidget(chevron)
        self.chevron_action.setVisible(False)
        self._pinned = pinned
        self.items: list[OverflowItem] = []
        self.removed: set[QAction] = set()
        self._widths: dict[QAction, int] = {}
        toolbar.addAction(self.chevron_action)
        self.rebuild()

    # -- structure -------------------------------------------------------
    def _classify(self, action: QAction) -> OverflowItem:
        if action.isSeparator():
            return OverflowItem(ItemKind.SEPARATOR, action)
        widget = self.toolbar.widgetForAction(action)
        if id(action) in self._pinned or (widget is not None and id(widget) in self._pinned):
            return OverflowItem(ItemKind.PINNED, action, widget)
        if isinstance(action, QWidgetAction) and widget is not None:
            kind = classify_widget(widget)
            # A widget action cannot be shown in a QMenu as-is (its default widget lives
            # in the toolbar); represent tool buttons by a proxy that clicks them.
            if kind is ItemKind.ACTION:
                kind = ItemKind.BUTTON
            return OverflowItem(kind, action, widget)
        return OverflowItem(ItemKind.ACTION, action, widget)

    def rebuild(self) -> None:
        """Re-read the toolbar, keeping removed actions at their relative position."""
        self.prune()
        old = {item.action: item for item in self.items}
        merged: list[QAction] = [a for a in self.toolbar.actions() if a is not self.chevron_action]
        previous: QAction | None = None
        for item in self.items:
            action = item.action
            if action in self.removed and action not in merged:
                pos = merged.index(previous) + 1 if previous in merged else 0
                merged.insert(pos, action)
            if action in merged:
                previous = action
        self.items = [old[a] if a in self.removed and a in old else self._classify(a) for a in merged]
        self.removed &= set(merged)

    def prune(self) -> None:
        """Forget actions whose C++ object was deleted while the controller tracked them."""
        self.items = [item for item in self.items if item.action is not None and isValid(item.action)]
        self.removed = {a for a in self.removed if isValid(a)}
        self._widths = {a: w for a, w in self._widths.items() if isValid(a)}

    def forget_removed(self) -> None:
        """The toolbar was cleared: actions it no longer had are gone for good."""
        self.removed.clear()
        self.items = []

    def ensure_chevron_last(self) -> None:
        actions = self.toolbar.actions()
        if not actions or actions[-1] is not self.chevron_action:
            if self.chevron_action in actions:
                self.toolbar.removeAction(self.chevron_action)
            self.toolbar.addAction(self.chevron_action)

    # -- geometry --------------------------------------------------------
    def is_horizontal(self) -> bool:
        return self.toolbar.orientation() == Qt.Orientation.Horizontal

    def measure(self, item: OverflowItem) -> int:
        action = item.action
        if action is None or not action.isVisible():
            return 0
        widget = self.toolbar.widgetForAction(action)
        if widget is None:
            return self._widths.get(action, 0)
        width = _hint_width(widget)
        self._widths[action] = width
        return width

    def spacing(self) -> int:
        return max(0, self.toolbar.style().pixelMetric(
            QStyle.PixelMetric.PM_ToolBarItemSpacing, None, self.toolbar))

    def available(self) -> int:
        style = self.toolbar.style()
        margins = self.toolbar.contentsMargins()
        width = self.toolbar.width() - margins.left() - margins.right()
        layout = self.toolbar.layout()
        if layout is not None:
            lm = layout.contentsMargins()
            width -= lm.left() + lm.right()
        if self.toolbar.isMovable():
            width -= style.pixelMetric(QStyle.PixelMetric.PM_ToolBarHandleExtent, None, self.toolbar)
            width -= self.spacing()
        return width

    def chevron_width(self) -> int:
        return _hint_width(self.chevron_action.defaultWidget())

    # -- mutation --------------------------------------------------------
    def apply(self, hidden: set[int]) -> bool:
        """Show/hide items; return True when an action was re-inserted."""
        reinserted = False
        for index, item in enumerate(self.items):
            action = item.action
            if action is None or not isValid(action):
                continue
            if index in hidden and action not in self.removed:
                self.toolbar.removeAction(action)
                self.removed.add(action)
            elif index not in hidden and action in self.removed:
                self.toolbar.insertAction(self._next_present(index), action)
                self.removed.discard(action)
                reinserted = True
        return reinserted

    def _next_present(self, index: int) -> QAction:
        for item in self.items[index + 1:]:
            if item.action is not None and isValid(item.action) and item.action not in self.removed:
                return item.action
        return self.chevron_action

    def restore_all(self) -> bool:
        """Put every hidden action back; return True when one was re-inserted."""
        reinserted = self.apply(set())
        self._widths.clear()
        return reinserted

    def set_chevron_visible(self, visible: bool) -> None:
        self.chevron_action.setVisible(visible)


class RowBackend:
    """Hide overflowing widgets of a horizontal ``QBoxLayout`` button row."""

    def __init__(self, container: QWidget, chevron: QWidget, pinned: set[int]) -> None:
        layout = container.layout()
        if not isinstance(layout, QBoxLayout):
            raise TypeError("overflow rows need a widget with a QBoxLayout")
        self.container = container
        self.layout = layout
        self.chevron = chevron
        self._pinned = pinned
        self.items: list[OverflowItem] = []
        self.hidden_widgets: set[QWidget] = set()
        self._fixed: list[int] = []  # widths of non-widget layout entries (spacers, sub-layouts)
        chevron.hide()
        layout.addWidget(chevron)
        self.rebuild()

    def rebuild(self) -> None:
        """Rows are re-read from the layout on every pass, so repopulation just works."""
        items: list[OverflowItem] = []
        fixed: list[int] = []
        for i in range(self.layout.count()):
            entry = self.layout.itemAt(i)
            widget = entry.widget()
            if widget is None:
                fixed.append(max(0, entry.minimumSize().width()))
            # PySide keeps QLayoutItem wrappers alive after Qt deletes the item (for example
            # when a widget moves to another layout); a stale wrapper is then handed out for
            # an unrelated object allocated at the same address.  Drop it right away.
            invalidate(entry)
            if widget is None or widget is self.chevron:
                continue
            if id(widget) in self._pinned:
                kind = ItemKind.PINNED
            else:
                kind = classify_widget(widget)
            action = widget.defaultAction() if kind is ItemKind.ACTION else None  # type: ignore[attr-defined]
            items.append(OverflowItem(kind, action, widget))
        self.items = items
        self._fixed = fixed
        present = {item.widget for item in items}
        self.hidden_widgets &= present

    def prune(self) -> None:
        self.items = [item for item in self.items if item.widget is not None and isValid(item.widget)]
        self.hidden_widgets = {w for w in self.hidden_widgets if isValid(w)}

    def ensure_chevron_last(self) -> None:
        if self.layout.indexOf(self.chevron) != self.layout.count() - 1:
            self.layout.removeWidget(self.chevron)
            self.layout.addWidget(self.chevron)

    def is_horizontal(self) -> bool:
        return self.layout.direction() in (QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.RightToLeft)

    def _caller_hidden(self, widget: QWidget) -> bool:
        return widget.isHidden() and widget not in self.hidden_widgets

    def measure(self, item: OverflowItem) -> int:
        widget = item.widget
        if widget is None or self._caller_hidden(widget):
            return 0
        if item.kind is ItemKind.PINNED:
            return max(widget.minimumSizeHint().width(), widget.minimumWidth(), 0)
        return _hint_width(widget)

    def spacing(self) -> int:
        spacing = self.layout.spacing()
        if spacing < 0:
            spacing = self.container.style().pixelMetric(
                QStyle.PixelMetric.PM_LayoutHorizontalSpacing, None, self.container)
        return max(0, spacing)

    def available(self) -> int:
        margins = self.layout.contentsMargins()
        width = self.container.contentsRect().width() - margins.left() - margins.right()
        # Spacers and nested layouts keep their minimum width plus one spacing each.
        return width - sum(w + self.spacing() for w in self._fixed)

    def chevron_width(self) -> int:
        return _hint_width(self.chevron)

    def minimum_width(self) -> int:
        """Narrowest width the row needs: margins, pinned items, spacers and the chevron."""
        margins = self.layout.contentsMargins()
        spacing = self.spacing()
        pinned = [self.measure(item) for item in self.items if item.kind is ItemKind.PINNED]
        return (margins.left() + margins.right() + self.chevron_width()
                + sum(w + spacing for w in pinned + self._fixed))

    def apply(self, hidden: set[int]) -> bool:
        for index, item in enumerate(self.items):
            widget = item.widget
            if widget is None:
                continue
            if index in hidden and widget not in self.hidden_widgets and not widget.isHidden():
                widget.hide()
                self.hidden_widgets.add(widget)
            elif index not in hidden and widget in self.hidden_widgets:
                self.hidden_widgets.discard(widget)
                widget.show()
        return False

    def restore_all(self) -> bool:
        return self.apply(set())

    def set_chevron_visible(self, visible: bool) -> None:
        self.chevron.setVisible(visible)
