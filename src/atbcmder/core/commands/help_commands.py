"""
Help commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_HelpIndex", "Help index", "F1", "help-contents"),
    ("cm_HelpContents", "Help contents", "F1", "help-contents"),
    ("cm_HelpKeyboard", "Keyboard shortcuts help", "", "input-keyboard"),
    ("cm_HelpAbout", "About", "", "help-about"),
    ("cm_Keyboard", "Keyboard reference", "", ""),
    ("cm_CheckForUpdate", "Check for updates", "", ""),
    ("cm_Changelog", "Show changelog", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Help", default_shortcut=shortcut, icon_name=icon)