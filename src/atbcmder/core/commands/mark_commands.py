"""
File marking / selection commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_MarkPlus", "Mark group", ['Num+'], "FilePanel", "list-add"),
    ("cm_MarkMinus", "Unmark group", ['Num-'], "FilePanel", "list-remove"),
    ("cm_SelectOrDeselectFile", "Select or deselect file", ['Space', 'Insert'], "FilePanel", ""),
    ("cm_MarkCurrentExtension", "Mark all with same extension", ['Shift+Num+'], "Main", ""),
    ("cm_UnmarkCurrentExt", "Unmark all with same extension", [], "Main", ""),
    ("cm_MarkCurrentName", "Mark all with same name", [], "Main", ""),
    ("cm_UnmarkCurrentName", "Unmark all with same name", [], "Main", ""),
    ("cm_MarkInvert", "Invert selection", ['Num*'], "FilePanel", "edit-invert"),
    ("cm_ClearAll", "Clear all marks", [], "Main", ""),
    ("cm_MarkGroup", "Mark group by pattern", [], "Main", ""),
    ("cm_UnmarkGroup", "Unmark group by pattern", [], "Main", ""),
    ("cm_MarkMarkAll", "Select all items in current panel", ['Ctrl+A', 'Ctrl+Num+', 'Meta+A'], "Main", "edit-select-all"),
    ("cm_MarkUnmarkAll", "Deselect all items in current panel", ['Ctrl+Shift+A', 'Ctrl+Num-', 'Meta+Shift+A'], "Main", "edit-select-none"),
    ("cm_CopyToClipboard", "Copy to clipboard", ['Ctrl+C', 'Meta+C'], "Main", "edit-copy"),
    ("cm_CutToClipboard", "Cut to clipboard", ['Ctrl+X', 'Meta+X'], "Main", "edit-cut"),
    ("cm_PasteFromClipboard", "Paste from clipboard", ['Ctrl+V', 'Meta+V'], "Main", "edit-paste"),
    ("cm_PasteAsMove", "Paste as move", ['Meta+Alt+V', 'Ctrl+Alt+V'], "Main", "edit-paste"),
    ("cm_MarkCopyNames", "Copy marked names", [], "Main", ""),
    ("cm_MarkByDate", "Mark by date", [], "Main", ""),
    ("cm_MarkBySize", "Mark by size", [], "Main", ""),
    ("cm_MarkByAttr", "Mark by attributes", [], "Main", ""),
    ("cm_MarkByContent", "Mark by content", [], "Main", ""),
    ("cm_CompareDirectories", "Compare directories", [], "Main", ""),
    ("cm_MarkCurrentNameExt", "Select All with Same Name and Extension", [], "Main", ""),
    ("cm_UnmarkCurrentNameExt", "Unselect All with Same Name and Extension", [], "Main", ""),
    ("cm_UnmarkCurrentExtension", "Unmark Current Extension", [], "Main", ""),
    ("cm_LoadSelectionFromClip", "Load Selection from Clipboard", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Mark", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)