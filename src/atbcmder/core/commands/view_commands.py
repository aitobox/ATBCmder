"""
View mode commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_BriefView", "Brief view", "Ctrl+F1", "view-list"),
    ("cm_ColumnsView", "Columns view", "Ctrl+F2", "view-columns"),
    ("cm_ThumbnailsView", "Thumbnails view", "Ctrl+F3", "view-grid"),
    ("cm_FlatView", "Flat view", "Ctrl+B", "view-list-tree"),
    ("cm_TreeView", "Tree view", "Ctrl+F5", "view-tree"),
    ("cm_QuickView", "Quick view (preview)", "Ctrl+Q", "document-preview"),
    ("cm_ListView", "List view", "", "view-list-details"),
    ("cm_ShowHiddenFiles", "Toggle hidden files", "Ctrl+H", ""),
    ("cm_ShowSysFiles", "Toggle system files", "", ""),
    ("cm_QuickFilter", "Quick filter", "Ctrl+F", ""),
    ("cm_QuickSearch", "Quick search", "", ""),
    ("cm_FileNameColor", "Set filename color", "", ""),
    ("cm_ArchiveView", "View as archive", "", ""),
    ("cm_VisitHomepage", "Visit homepage", "", ""),
    ("cm_ShowTabs", "Toggle tabs bar", "", ""),
    ("cm_ShowStatusBar", "Toggle status bar", "", ""),
    ("cm_VisButtonbar", "Show/Hide Toolbar", "", ""),
    ("cm_ShowCommandLine", "Toggle command line", "", ""),
    ("cm_ShowDriveButtons", "Toggle drive buttons", "", ""),
    ("cm_ShowMenuBar", "Toggle menu bar", "", ""),
    ("cm_ShowButtons", "Toggle buttons", "", ""),
    ("cm_ShowDirTree", "Toggle directory tree", "", ""),
    ("cm_ShowLog", "Show log window", "", ""),
    ("cm_ShowQuickFilter", "Toggle quick filter panel", "", ""),
    ("cm_TwoDrives", "Two drives view", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="View", default_shortcut=shortcut, icon_name=icon)