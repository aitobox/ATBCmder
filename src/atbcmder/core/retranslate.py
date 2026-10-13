"""
Live re-translation helper for widgets following the ``retranslate_ui()``
convention.

When the user switches language at runtime (:func:`atbcmder.core.i18n.change_language`),
the registered subscriber calls :func:`retranslate_all` which walks every
top-level widget and recursively calls ``retranslate_ui()`` on each widget
that defines it. Widget authors implement ``retranslate_ui`` to re-apply
all translatable labels, titles, tooltips and status tips via :func:`tr`.
"""
from __future__ import annotations

from PySide6.QtWidgets import QApplication, QWidget

from .i18n import _ensure_qt_translator, retranslate_standard_buttons_in_widget


def retranslate_all() -> None:
    """Re-apply translations to every top-level widget tree.

    Safe to call when no :class:`QApplication` exists (no-op). Idempotent:
    calling repeatedly is harmless. Widgets lacking ``retranslate_ui`` are
    skipped silently.
    """
    app = QApplication.instance()
    if app is None:
        return
    _ensure_qt_translator()
    for top in app.topLevelWidgets():
        _walk(top)


def _walk(w: QWidget) -> None:
    retranslate_standard_buttons_in_widget(w)
    method = getattr(w, "retranslate_ui", None)
    if callable(method):
        method()
    # ``findChildren`` already returns the full descendant tree, so we
    # call ``retranslate_ui`` on each (no further recursion needed).
    for child in w.findChildren(QWidget):
        m = getattr(child, "retranslate_ui", None)
        if callable(m):
            m()