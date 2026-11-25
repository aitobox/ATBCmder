"""
UI Action Builder Helper for MainWindow.
Encapsulates QAction instantiation and CommandRegistry binding.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QWidget

from atbcmder.core.cmd_registry import get_registry
from atbcmder.core.i18n import tr


def create_action(
    parent: QWidget,
    text: str,
    cmd_id: str,
    callback: Callable,
    shortcut: Optional[str] = None,
    icon_name: Optional[str] = None,
) -> QAction:
    """Create a QAction, connect callback, set shortcut, and register into CommandRegistry."""
    action = QAction(tr(text), parent)  # i18n: dynamic
    if icon_name:
        from .utils import get_action_icon
        action.setIcon(get_action_icon(cmd_id, icon_name))
    action.triggered.connect(callback)

    reg = get_registry()
    info = reg.get_info(cmd_id)
    if shortcut:
        action.setShortcut(QKeySequence(shortcut))
    elif info and info.default_shortcuts:
        action.setShortcut(QKeySequence(info.default_shortcuts[0]))

    if info and info.status == "stub":
        reg.bind_handler(cmd_id, callback)

    return action
