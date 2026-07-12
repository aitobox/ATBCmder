"""
Sorting commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_SortByName", "Sort by name", "Ctrl+F1", ""),
    ("cm_SortByExt", "Sort by extension", "Ctrl+F2", ""),
    ("cm_SortByDate", "Sort by date", "Ctrl+F3", ""),
    ("cm_SortBySize", "Sort by size", "Ctrl+F4", ""),
    ("cm_SortByAttr", "Sort by attributes", "", ""),
    ("cm_SortNone", "No sorting", "", ""),
    ("cm_SortReverse", "Reverse sort order", "", ""),
    ("cm_SortByContent", "Sort by content", "", ""),
    ("cm_SortCaseSensitive", "Toggle case-sensitive sort", "", ""),
    ("cm_SortFolderFirst", "Folders first", "", ""),
    ("cm_SortDescending", "Sort descending", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Sort", default_shortcut=shortcut, icon_name=icon)