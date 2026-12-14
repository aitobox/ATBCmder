"""
Help commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_HelpIndex", "Help index", [], "Main", "help-contents"),
    ("cm_HelpContents", "Help contents", ['F1'], "Main", "help-contents"),
    ("cm_Tutorial", "Interactive tutorial", [], "Main", "help-browser"),
    ("cm_HelpKeyboard", "Keyboard shortcuts help", [], "Main", "input-keyboard"),
    ("cm_HelpAbout", "About", [], "Main", "help-about"),
    ("cm_Keyboard", "Keyboard reference", [], "Main", ""),
    ("cm_CheckForUpdate", "Check for updates", [], "Main", ""),
    ("cm_Changelog", "Show changelog", [], "Main", ""),
    ("cm_ReleaseNotes", "Release Notes", [], "Main", ""),
    ("cm_VisitHomePage", "Visit Homepage", [], "Main", ""),
    ("cm_CheckForUpdates", "Check for Updates", [], "Main", ""),
    ("cm_GetMacOSVersion", "Get ATBCmder for macOS", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Help", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)