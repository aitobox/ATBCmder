"""
Sorting commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_SortByName", "Sort by name", ['Ctrl+F3'], "Main", ""),
    ("cm_SortByExt", "Sort by extension", ['Ctrl+F4'], "Main", ""),
    ("cm_SortByDate", "Sort by date", ['Ctrl+F5'], "Main", ""),
    ("cm_SortBySize", "Sort by size", ['Ctrl+F6'], "Main", ""),
    ("cm_SortByAttr", "Sort by attributes", [], "Main", ""),
    ("cm_SortReverse", "Reverse sort order", [], "Main", ""),
    ("cm_SortCaseSensitive", "Toggle case-sensitive sort", [], "Main", ""),
    ("cm_SortFolderFirst", "Folders first", [], "Main", ""),
    ("cm_SortDescending", "Sort descending", [], "Main", ""),
    ("cm_SetSortMode", "Set sort options", [], "Main", ""),
    ("cm_UniversalSingleDirectSort", "Sort panel by column", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Sort", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)