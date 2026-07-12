"""
File marking / selection commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_MarkPlus", "Mark group", "Shift+F1", "list-add"),
    ("cm_MarkMinus", "Unmark group", "Shift+F2", "list-remove"),
    ("cm_MarkAll", "Mark all files", "Ctrl+A", "edit-select-all"),
    ("cm_UnmarkAll", "Unmark all files", "Ctrl+Shift+A", ""),
    ("cm_MarkCurrentExt", "Mark all with same extension", "Alt+F8", ""),
    ("cm_UnmarkCurrentExt", "Unmark all with same extension", "", ""),
    ("cm_MarkCurrentName", "Mark all with same name", "", ""),
    ("cm_UnmarkCurrentName", "Unmark all with same name", "", ""),
    ("cm_MarkInvert", "Invert selection", "*", "edit-invert"),
    ("cm_MarkPlus", "Mark group", "", ""),
    ("cm_MarkMinus", "Unmark group", "", ""),
    ("cm_ClearAll", "Clear all marks", "Ctrl+L", ""),
    ("cm_MarkGroup", "Mark group by pattern", "", ""),
    ("cm_UnmarkGroup", "Unmark group by pattern", "", ""),
    ("cm_MarkMarkAll", "Toggle mark all", "", ""),
    ("cm_MarkCopyNames", "Copy marked names", "", ""),
    ("cm_MarkByDate", "Mark by date", "", ""),
    ("cm_MarkBySize", "Mark by size", "", ""),
    ("cm_MarkByAttr", "Mark by attributes", "", ""),
    ("cm_MarkByContent", "Mark by content", "", ""),
    ("cm_CompareDirectories", "Compare directories", "", ""),
    ("cm_SelectAll", "Select all", "", ""),
    ("cm_DeselectAll", "Deselect all", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Mark", default_shortcut=shortcut, icon_name=icon)