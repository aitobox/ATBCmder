"""Re-style a widget whenever the theme or appearance changes.

``bind_theme(widget, apply)`` calls ``apply()`` once now and again on every
``ThemeManager.theme_changed``. The connection holds the widget only weakly and is dropped
when the widget is destroyed, so short-lived dialogs and overlays do not leak or receive
calls after deletion.
"""
from __future__ import annotations

import weakref
from collections.abc import Callable
from dataclasses import asdict

from PySide6.QtCore import QObject
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from ..core.theme_manager import ThemeManager
from ..utils.qt_utils import safe_disconnect


def bind_theme(widget: QObject, apply: Callable[[], None]) -> None:
    """Run *apply* now and after each theme change while *widget* is alive.

    A bound-method *apply* is held through a weak reference; any other callable is held
    strongly, so it must reference widgets only weakly.
    """
    if getattr(apply, "__self__", None) is not None:
        # Bound methods are held weakly so the binding never keeps their owner alive.
        method_ref = weakref.WeakMethod(apply)  # type: ignore[arg-type]

        def resolve() -> Callable[[], None] | None:
            return method_ref()
    else:
        def resolve() -> Callable[[], None] | None:
            return apply

    widget_ref = weakref.ref(widget)
    signal = ThemeManager.instance().theme_changed

    def on_theme(_theme: str = "") -> None:
        target = widget_ref()
        callback = resolve()
        if target is None or callback is None or not isValid(target):
            safe_disconnect(signal, on_theme)
            return
        callback()

    def on_destroyed(*_args: object) -> None:
        safe_disconnect(signal, on_theme)

    # Keep the slot alive as long as the widget; ``destroyed`` cleans the connection.
    slots = widget.__dict__.setdefault("_theme_binding_slots", [])
    slots.append(on_theme)
    signal.connect(on_theme)
    widget.destroyed.connect(on_destroyed)
    apply()


def _rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


def theme_tokens() -> dict[str, str]:
    """The current theme tokens as a dict, for ``str.format`` QSS templates.

    Besides the ``ThemeTokens`` fields it offers ``selection_tint`` (the selection colour
    at 25% opacity) for soft selected backgrounds.
    """
    tokens = asdict(ThemeManager.instance().tokens())
    tokens["selection_tint"] = _rgba(tokens["selection"], 0.25)
    return tokens


def bind_style(widget: QWidget, template: str) -> None:
    """Keep *widget*'s style sheet as *template* formatted with the current tokens.

    Example: ``bind_style(label, "color: {danger}; font-style: italic;")``. Literal QSS
    braces must be doubled (``{{`` / ``}}``).
    """
    widget_ref = weakref.ref(widget)

    def apply() -> None:
        target = widget_ref()
        if target is not None and isValid(target):
            target.setStyleSheet(template.format(**theme_tokens()))

    bind_theme(widget, apply)


def accent_fill() -> str:
    """The system accent for fills, borders and selections (follows the macOS accent)."""
    return ThemeManager.instance().tokens().selection


def accent_text() -> str:
    """The system accent as a text colour, contrast-checked against the surface."""
    return ThemeManager.instance().tokens().accent


def accent_pressed() -> str:
    """A darker accent for hover/pressed fills."""
    return QColor(accent_fill()).darker(112).name()
