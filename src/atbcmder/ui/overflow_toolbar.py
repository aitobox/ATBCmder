"""Responsive toolbar overflow: hide what does not fit behind a chevron dropdown.

Usage::

    controller = OverflowController(toolbar)                  # a QToolBar
    controller = OverflowController(row_widget, pinned=[edit]) # a QHBoxLayout row

Items that no longer fit disappear from right to left and are listed, in their
original order, in the menu of a trailing chevron button (``»``).  The chevron is
shown only while something is hidden.  Plain actions keep their icon, text,
tooltip, enabled/checked state, submenu and trigger because the very same
``QAction`` is placed in the menu; plain buttons get a proxy action that clicks
the real button.  Widgets that cannot live in a menu (line edits, spacers, status
widgets) are pinned and never hidden.

The container must receive its width from its parent (for example a toolbar in a
``QMainWindow`` toolbar area, or a row with an expanding size policy); a row's
minimum width is lowered so the parent can actually make it narrow.

``QToolBar`` repopulation is tracked automatically.  After restructuring a row
layout call :meth:`OverflowController.refresh`; a ``LayoutRequest`` also triggers
a deferred recalculation.
"""
from __future__ import annotations

import weakref
from typing import Callable, Iterable, TypeVar

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionEvent
from PySide6.QtWidgets import QMenu, QToolBar, QToolButton, QWidget

from ..core.i18n import safe_tr
from .overflow_backends import RowBackend, ToolBarBackend
from .overflow_items import OverflowItem, compute_hidden, populate_overflow_menu

_T = TypeVar("_T")

_RELAYOUT_EVENTS = {
    QEvent.Type.FontChange,
    QEvent.Type.StyleChange,
    QEvent.Type.LayoutDirectionChange,
}
_ACTION_EVENTS = {QEvent.Type.ActionAdded, QEvent.Type.ActionRemoved, QEvent.Type.ActionChanged}
_RESIZE_THROTTLE_MS = 16


class OverflowButton(QToolButton):
    """Chevron button that opens the menu of hidden toolbar items."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolbarOverflowButton")
        self.setAutoRaise(True)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setMenu(QMenu(self))
        self._update_glyph()
        self.retranslate_ui()

    def _update_glyph(self) -> None:
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        self.setText("«" if rtl else "»")

    def retranslate_ui(self) -> None:
        self.setToolTip(safe_tr("Show hidden toolbar buttons"))
        self.setAccessibleName(safe_tr("More toolbar buttons"))

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        elif event.type() == QEvent.Type.LayoutDirectionChange:
            self._update_glyph()
        super().changeEvent(event)


class OverflowController(QObject):
    """Keep a toolbar or button row within its width using an overflow menu."""

    #: Emitted after hidden ``QToolBar`` actions were put back.  ``QToolBar`` creates
    #: a fresh button for a re-inserted action, so callers that decorate toolbar
    #: buttons (tooltips, popup modes, accessible names) must do it again.
    widgets_recreated = Signal()

    def __init__(self, container: QWidget, *, pinned: Iterable[QWidget | QAction] = (),
                 parent: QObject | None = None) -> None:
        super().__init__(parent or container)
        self.container = container
        self.overflow_button = OverflowButton(container)
        self._updating = False
        self._mutating = False
        pinned_ids = {id(obj) for obj in pinned}
        self._pending_restore = False
        self._pending_rebuild = False
        self._recreated = False
        self._pending_forget = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._flush)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(_RESIZE_THROTTLE_MS)
        self._resize_timer.timeout.connect(self.update)
        self._mutating = True
        try:
            if isinstance(container, QToolBar):
                self._backend: ToolBarBackend | RowBackend = ToolBarBackend(
                    container, self.overflow_button, pinned_ids)
                container.iconSizeChanged.connect(self._schedule_refresh)
                container.toolButtonStyleChanged.connect(self._schedule_refresh)
                container.orientationChanged.connect(self._schedule_refresh)
            else:
                self._backend = RowBackend(container, self.overflow_button, pinned_ids)
        finally:
            self._mutating = False
        self.overflow_button.menu().aboutToShow.connect(self._populate_menu)
        self._label_chevron_action()
        container.installEventFilter(self)
        try:
            from ..core.theme_manager import ThemeManager
            from ..utils.qt_utils import safe_disconnect
            signal = ThemeManager.instance().theme_changed
            self_ref = weakref.ref(self)

            def on_theme(*_args: object) -> None:
                ctrl = self_ref()
                if ctrl is None:
                    safe_disconnect(signal, on_theme)
                    return
                ctrl._schedule_refresh()

            def on_destroyed(*_args: object) -> None:
                safe_disconnect(signal, on_theme)

            self._theme_slot = on_theme
            signal.connect(on_theme)
            self.destroyed.connect(on_destroyed)
        except (ImportError, RuntimeError):  # theming is optional for bare widgets in tests
            pass
        self.update()

    # -- public API ------------------------------------------------------
    def hidden_items(self) -> list[OverflowItem]:
        """Items currently moved into the overflow menu, in original order."""
        backend = self._backend
        backend.prune()
        if isinstance(backend, ToolBarBackend):
            return [item for item in backend.items if item.action in backend.removed]
        return [item for item in backend.items if item.widget in backend.hidden_widgets]

    @property
    def chevron_action(self) -> QAction | None:
        """The toolbar action hosting the chevron (``None`` for button rows)."""
        backend = self._backend
        return backend.chevron_action if isinstance(backend, ToolBarBackend) else None

    def item_widths(self) -> list[tuple[OverflowItem, int]]:
        """Every tracked item with its width, including items in the overflow menu.

        Hidden toolbar actions report the width they had when last shown, so callers
        can reason about the full content width without re-inserting anything.
        """
        backend = self._backend
        backend.prune()
        return [(item, backend.measure(item)) for item in backend.items]

    def refresh(self) -> None:
        """Re-read the container's structure, re-measure everything and refit."""
        self._pending_restore = self._pending_rebuild = True
        self._flush()

    def set_widget_visible(self, widget: QWidget, visible: bool) -> None:
        """Show or hide a widget of a button row for good, whether or not it is in the menu now.

        Calling ``setVisible`` directly puts a widget from the menu back into a full row.
        """
        backend = self._backend
        if isinstance(backend, RowBackend):
            backend.hidden_widgets.discard(widget)
        widget.setVisible(visible)
        self._schedule(rebuild=True)

    def retranslate_ui(self) -> None:
        self.overflow_button.retranslate_ui()
        self._label_chevron_action()

    def _label_chevron_action(self) -> None:
        """Give the chevron's toolbar action the button's label, for menus and accessibility."""
        action = self.chevron_action
        if action is not None:
            action.setText(self.overflow_button.accessibleName())
            action.setToolTip(self.overflow_button.toolTip())

    def _current_hidden_indices(self) -> set[int]:
        backend = self._backend
        if isinstance(backend, ToolBarBackend):
            return {idx for idx, item in enumerate(backend.items) if item.action in backend.removed}
        return {idx for idx, item in enumerate(backend.items) if item.widget in backend.hidden_widgets}

    def _ensure_chevron_visibility(self, visible: bool) -> None:
        backend = self._backend
        if isinstance(backend, ToolBarBackend):
            if backend.chevron_action.isVisible() != visible:
                self._mutate(lambda: backend.set_chevron_visible(visible))
        elif (not backend.chevron.isHidden()) != visible:
            self._mutate(lambda: backend.set_chevron_visible(visible))

    def _schedule_resize_update(self) -> None:
        if not self._resize_timer.isActive():
            self._resize_timer.start()

    def update(self) -> None:
        """Fit the current items into the available width."""
        if self._updating:
            return
        if self._resize_timer.isActive():
            self._resize_timer.stop()
        # Never re-insert actions a QToolBar.clear() threw away before _flush() ran.
        self._apply_pending_forget()
        backend = self._backend
        backend.prune()
        # Re-attach the chevron right away (QToolBar.clear() detaches it), even while hidden.
        self._mutate(backend.ensure_chevron_last)
        if not self.container.isVisible():
            return  # a Show event refits once the container has real geometry
        self._updating = True
        try:
            if not backend.is_horizontal():
                if self._current_hidden_indices():
                    self._restore()
                self._ensure_chevron_visibility(False)
                return
            if isinstance(backend, RowBackend):
                min_w = backend.minimum_width()
                if self.container.minimumWidth() != min_w:
                    self.container.setMinimumWidth(min_w)
            # A second pass re-measures actions that were just re-inserted, whose
            # cached width may be stale after a text or icon change.
            for _ in range(2):
                entries = [(backend.measure(item), item.kind) for item in backend.items]
                hidden = compute_hidden(entries, backend.available(), backend.spacing(),
                                        backend.chevron_width())
                if hidden == self._current_hidden_indices():
                    self._ensure_chevron_visibility(bool(hidden))
                    break
                reinserted = self._mutate(lambda h=hidden: backend.apply(h))
                self._ensure_chevron_visibility(bool(hidden))
                self._recreated |= reinserted
                if not reinserted:
                    break
        finally:
            self._updating = False
            if self._recreated:
                self._recreated = False
                self.widgets_recreated.emit()

    # -- internals -------------------------------------------------------
    def _mutate(self, fn: Callable[[], _T]) -> _T:
        """Run *fn* while ignoring the action/layout events it causes."""
        previous, self._mutating = self._mutating, True
        try:
            return fn()
        finally:
            self._mutating = previous

    def _apply_pending_forget(self) -> None:
        if self._pending_forget and isinstance(self._backend, ToolBarBackend):
            self._pending_forget = False
            self._mutate(self._backend.forget_removed)
            self._mutate(self._backend.rebuild)

    def _restore(self) -> None:
        self._recreated |= bool(self._mutate(self._backend.restore_all))

    def _schedule(self, *, rebuild: bool = False, restore: bool = False) -> None:
        self._pending_rebuild |= rebuild
        self._pending_restore |= restore
        self._timer.start()

    def _schedule_refresh(self, *_args: object) -> None:
        """Fonts, styles, icon sizes or themes changed: every width must be re-measured."""
        self._schedule(rebuild=True, restore=True)

    def _flush(self) -> None:
        self._timer.stop()
        restore, rebuild = self._pending_restore, self._pending_rebuild
        self._pending_restore = self._pending_rebuild = False
        self._apply_pending_forget()
        if rebuild:
            self._mutate(self._backend.rebuild)
        if restore:
            self._restore()
            self._mutate(self._backend.rebuild)
        self.update()

    def _populate_menu(self) -> None:
        populate_overflow_menu(self.overflow_button.menu(), self.hidden_items())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # While a closed window is collected, Python may clear this object before Qt
        # deletes it. An error raised here would surface in unrelated code.
        container = self.__dict__.get("container")
        if container is None:
            return False
        if watched is container:
            etype = event.type()
            if etype == QEvent.Type.Show:
                self.update()
            elif etype == QEvent.Type.Resize:
                self._schedule_resize_update()
            elif etype in _RELAYOUT_EVENTS:
                self._schedule_refresh()
            elif etype == QEvent.Type.LayoutRequest and not self._mutating:
                # Row children may have been added, removed or resized.
                self._schedule(rebuild=isinstance(self._backend, RowBackend))
            elif etype in _ACTION_EVENTS and not self._mutating:
                self._on_action_event(event)  # type: ignore[arg-type]
        return super().eventFilter(watched, event)

    def _on_action_event(self, event: QActionEvent) -> None:
        backend = self._backend
        if not isinstance(backend, ToolBarBackend):
            return
        # Only record what happened: this runs inside QToolBar.removeAction()/clear(),
        # and dropping references here can free objects the toolbar is still iterating.
        # The bookkeeping happens in _flush(); rebuild() forgets actions that left.
        if event.type() == QEvent.Type.ActionRemoved and event.action() is backend.chevron_action:
            self._pending_forget = True  # only QToolBar.clear() removes our own action
        # Enabled/checked/text changes only need a refit; structure changes a rebuild.
        self._schedule(rebuild=event.type() != QEvent.Type.ActionChanged)
