"""Accessibility baseline helpers for VoiceOver and keyboard-only use.

``apply_accessibility(root)`` fills gaps without overriding deliberate choices:

* icon-only buttons (no readable text) get an accessible name from their tooltip or
  rich tooltip title;
* ``"Label:"`` captions get the input next to them as buddy, so VoiceOver reads the
  caption with the field and the label's mnemonic focuses it.

``apply_visual_tab_order(root)`` orders the Tab chain of the visible inputs of a dialog
top-to-bottom, left-to-right, which is what keyboard users expect.
"""
from __future__ import annotations

import re
from itertools import pairwise

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QSlider,
    QTextEdit,
    QWidget,
)

from ..core.i18n import tr

_INPUT_TYPES = (
    QLineEdit, QComboBox, QAbstractSpinBox, QAbstractItemView, QPlainTextEdit, QTextEdit,
    QSlider, QAbstractButton,
)
_WORD_RE = re.compile(r"\w", re.UNICODE)
_CAPTION_ENDINGS = (":", "：")
_ELLIPSES = ("...", "…")
_AUTO_NAME = "_a11y_auto_name"
# Row tolerance (px) when deciding that two widgets sit on the same visual line.
_ROW_TOLERANCE = 12


def has_readable_text(button: QAbstractButton) -> bool:
    """True when the button shows at least one letter or digit (not just "…" or an emoji)."""
    return bool(_WORD_RE.search(button.text() or ""))


def _plain(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").strip()


def is_internal_button(button: QAbstractButton) -> bool:
    """Qt-internal buttons that VoiceOver exposes through their view (table corner button)."""
    return isinstance(button.parentWidget(), QAbstractItemView)


def accessible_name_for(button: QAbstractButton) -> str:
    """Best available spoken name for an icon-only button."""
    if (button.text() or "").strip() in _ELLIPSES:
        return tr("Browse...")
    if button.objectName() == "qt_toolbar_ext_button":  # QToolBar's overflow chevron
        return tr("More toolbar buttons")
    rich = getattr(button, "_rich_tooltip_data", None)
    title = getattr(rich, "title", "") if rich is not None else ""
    for candidate in (title, button.toolTip(), button.statusTip()):
        name = _plain(candidate).split("\n", 1)[0].strip()
        if name:
            return name
    return ""


def name_icon_buttons(root: QWidget) -> int:
    """Give icon-only buttons under *root* an accessible name; returns how many changed.

    Names set here are remembered, so a later pass (e.g. after a language switch)
    refreshes them, while names set explicitly by the widget's owner are kept.
    """
    changed = 0
    for button in root.findChildren(QAbstractButton):
        if has_readable_text(button) or is_internal_button(button):
            continue
        current = button.accessibleName()
        if current and current != getattr(button, _AUTO_NAME, None):
            continue
        name = accessible_name_for(button)
        if name and name != current:
            button.setAccessibleName(name)
            setattr(button, _AUTO_NAME, name)
            changed += 1
    return changed


def _is_input(widget: QWidget | None) -> bool:
    return (
        widget is not None
        and not isinstance(widget, QLabel)
        and isinstance(widget, _INPUT_TYPES)
        and bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus)
    )


def _first_input(item_widget: QWidget | None, item_layout: QLayout | None) -> QWidget | None:
    if _is_input(item_widget):
        return item_widget
    if item_widget is not None:
        for child in item_widget.findChildren(QWidget):
            if _is_input(child):
                return child
    if item_layout is not None:
        for i in range(item_layout.count()):
            item = item_layout.itemAt(i)
            found = _first_input(item.widget(), item.layout())
            if found is not None:
                return found
    return None


def _find_layout(layout: QLayout, widget: QWidget) -> QLayout | None:
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return layout
        if item.layout() is not None:
            found = _find_layout(item.layout(), widget)
            if found is not None:
                return found
    return None


def _partner_in_layout(layout: QLayout, label: QLabel) -> QWidget | None:
    index = layout.indexOf(label)
    if index < 0:
        return None
    if isinstance(layout, QFormLayout):
        row, role = layout.getWidgetPosition(label)
        if role == QFormLayout.ItemRole.LabelRole:
            field = layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if field is not None:
                return _first_input(field.widget(), field.layout())
        return None
    if isinstance(layout, QGridLayout):
        row, col, _rs, cs = layout.getItemPosition(index)
        for r, c in ((row, col + cs), (row + 1, col)):
            item = layout.itemAtPosition(r, c)
            if item is not None:
                found = _first_input(item.widget(), item.layout())
                if found is not None:
                    return found
        return None
    # Box layouts: the next item that holds an input.
    for i in range(index + 1, layout.count()):
        item = layout.itemAt(i)
        if isinstance(item.widget(), QLabel):
            return None
        found = _first_input(item.widget(), item.layout())
        if found is not None:
            return found
    return None


def link_label_buddies(root: QWidget) -> int:
    """Set the buddy of ``"Caption:"`` labels to their input; returns how many changed."""
    changed = 0
    for label in root.findChildren(QLabel):
        if label.buddy() is not None or not label.text().strip().endswith(_CAPTION_ENDINGS):
            continue
        parent = label.parentWidget()
        layout = parent.layout() if parent is not None else None
        owner = _find_layout(layout, label) if layout is not None else None
        partner = _partner_in_layout(owner, label) if owner is not None else None
        if partner is not None:
            label.setBuddy(partner)
            changed += 1
    return changed


def apply_accessibility(root: QWidget) -> None:
    """Name icon-only buttons and link caption labels under *root*."""
    name_icon_buttons(root)
    link_label_buddies(root)


def _tab_focusable(widget: QWidget) -> bool:
    return (
        widget.isVisible()
        and widget.isEnabled()
        and bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus)
        and widget.focusProxy() is None
    )


def apply_visual_tab_order(root: QWidget) -> list[QWidget]:
    """Chain the visible, focusable widgets of *root* in reading order.

    Widgets are sorted into rows (top to bottom) and, within a row, left to right.
    Children of composite inputs (e.g. a spin box's line edit) are skipped. Returns the
    resulting order.
    """
    candidates = [
        w for w in root.findChildren(QWidget)
        if _tab_focusable(w) and not isinstance(w.parentWidget(), (QAbstractSpinBox, QComboBox))
        and w.window() is root.window()
    ]

    def key(widget: QWidget) -> tuple[int, int]:
        pos = widget.mapTo(root, QPoint(0, 0))
        return pos.y(), pos.x()

    positioned = sorted(candidates, key=key)
    rows: list[list[QWidget]] = []
    for widget in positioned:
        y = key(widget)[0]
        if rows and abs(key(rows[-1][0])[0] - y) <= _ROW_TOLERANCE:
            rows[-1].append(widget)
        else:
            rows.append([widget])
    order = [w for row in rows for w in sorted(row, key=lambda w: key(w)[1])]
    for first, second in pairwise(order):
        QWidget.setTabOrder(first, second)
    return order
