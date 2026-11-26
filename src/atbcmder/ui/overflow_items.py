"""Item model, fit algorithm and menu population for responsive toolbar overflow.

The overflow controller (``overflow_toolbar.py``) turns a toolbar or a horizontal
button row into a list of :class:`OverflowItem` entries, asks :func:`compute_hidden`
which of them no longer fit, and fills the chevron's menu with
:func:`populate_overflow_menu`.  Everything here is independent of how items are
actually hidden, so both backends share it.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractButton, QFrame, QMenu, QPushButton, QToolButton, QWidget


class ItemKind(Enum):
    """How an item behaves when space runs out."""

    ACTION = "action"        # backed by a QAction; the action itself goes into the menu
    BUTTON = "button"        # plain QAbstractButton; a proxy action clicks it
    SEPARATOR = "separator"  # collapsible divider; becomes a menu separator
    PINNED = "pinned"        # never hidden (edits, spacers, status widgets, ...)


@dataclass(eq=False)
class OverflowItem:
    """One toolbar entry in its original order."""

    kind: ItemKind
    action: QAction | None = None
    widget: QWidget | None = None

    @property
    def collapsible(self) -> bool:
        return self.kind is not ItemKind.PINNED


def classify_widget(widget: QWidget) -> ItemKind:
    """Classify a widget living in a button row (or a toolbar widget action)."""
    if isinstance(widget, QToolButton) and widget.defaultAction() is not None:
        return ItemKind.ACTION
    if isinstance(widget, QAbstractButton):
        return ItemKind.BUTTON
    if isinstance(widget, QFrame) and widget.frameShape() in (QFrame.Shape.VLine, QFrame.Shape.HLine):
        return ItemKind.SEPARATOR
    return ItemKind.PINNED


def compute_hidden(entries: Sequence[tuple[int, ItemKind]], available: int,
                   spacing: int, chevron_width: int) -> set[int]:
    """Return the indices of *entries* that must move into the overflow menu.

    *entries* are ``(width, kind)`` pairs in visual order; a width ``<= 0`` marks an
    item that currently takes no space (an invisible action) and is ignored.  When
    everything fits nothing is hidden.  Otherwise the chevron's width is reserved,
    pinned items always stay, and the longest prefix of collapsible items that still
    fits is kept, so items disappear strictly from the end (right to left).  A
    separator left dangling at the end of the visible run is hidden as well.
    """
    present = [(i, w, k) for i, (w, k) in enumerate(entries) if w > 0]
    if not present:
        return set()
    total = sum(w for _, w, _ in present) + spacing * (len(present) - 1)
    if total <= available:
        return set()

    # Cost of n visible items plus the chevron: sum(widths) + chevron + n * spacing.
    remaining = available - chevron_width
    remaining -= sum(w + spacing for _, w, k in present if k is ItemKind.PINNED)
    hidden: set[int] = set()
    overflowing = False
    for i, w, k in present:
        if k is ItemKind.PINNED:
            continue
        if not overflowing and w + spacing <= remaining:
            remaining -= w + spacing
        else:
            overflowing = True
            hidden.add(i)
    # Drop separators that would now trail the visible collapsible run.
    kept = [i for i, _, k in present if k is not ItemKind.PINNED and i not in hidden]
    while kept and entries[kept[-1]][1] is ItemKind.SEPARATOR:
        hidden.add(kept.pop())
    return hidden


def _button_text(button: QAbstractButton) -> str:
    """Menu label for a plain button.

    Glyph captions such as ``◀``, ``A-`` or ``1:1`` mean nothing in a menu, so the
    accessible name wins, then a caption with real words, then the first tooltip line.
    """
    text = button.text()
    if button.accessibleName():
        return button.accessibleName()
    if sum(ch.isalpha() for ch in text) >= 2:
        return text
    tip_lines = button.toolTip().strip().splitlines()
    return (tip_lines[0].strip() if tip_lines else "") or text or button.objectName()


def _proxy_for_button(button: QAbstractButton, menu: QMenu) -> QAction:
    """Create a menu action mirroring *button*; triggering it clicks the button."""
    proxy = QAction(button.icon(), _button_text(button), menu)
    proxy.setToolTip(button.toolTip())
    proxy.setEnabled(button.isEnabled())
    sub = button.menu() if isinstance(button, (QToolButton, QPushButton)) else None
    if sub is not None:
        proxy.setMenu(sub)
        return proxy
    if button.isCheckable():
        proxy.setCheckable(True)
        proxy.setChecked(button.isChecked())
    # click() keeps the real button's checked state and clicked/toggled signals intact.
    proxy.triggered.connect(lambda _checked=False, b=button: b.click())
    return proxy


def _proxy_for_textless_action(action: QAction, menu: QMenu) -> QAction:
    """Icon-only actions would render as blank menu rows; label them from the tooltip."""
    proxy = QAction(action.icon(), action.iconText() or action.toolTip(), menu)
    proxy.setToolTip(action.toolTip())
    proxy.setEnabled(action.isEnabled())
    if action.menu() is not None:
        proxy.setMenu(action.menu())
        return proxy
    if action.isCheckable():
        proxy.setCheckable(True)
        proxy.setChecked(action.isChecked())
    proxy.triggered.connect(lambda _checked=False, a=action: a.trigger())
    return proxy


def populate_overflow_menu(menu: QMenu, items: Sequence[OverflowItem]) -> None:
    """Fill *menu* with *items* (already in original order)."""
    menu.clear()
    menu.setToolTipsVisible(True)
    pending_separator = False
    for item in items:
        if item.kind is ItemKind.SEPARATOR:
            pending_separator = bool(menu.actions())
            continue
        if item.kind is ItemKind.ACTION and item.action is not None:
            if not item.action.isVisible():
                continue
            entry = item.action if item.action.text() else _proxy_for_textless_action(item.action, menu)
        elif item.kind is ItemKind.BUTTON and isinstance(item.widget, QAbstractButton):
            entry = _proxy_for_button(item.widget, menu)
        else:
            continue
        if pending_separator:
            menu.addSeparator()
            pending_separator = False
        menu.addAction(entry)
