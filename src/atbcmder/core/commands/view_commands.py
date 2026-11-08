"""
View mode commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_BriefView", "Brief view", ['Ctrl+F1'], "Main", "view-list"),
    ("cm_ColumnsView", "Columns view", ['Ctrl+F2'], "Main", "view-columns"),
    ("cm_ThumbnailsView", "Thumbnails view", ['Ctrl+Shift+F1'], "Main", "view-grid"),
    ("cm_FlatView", "Flat view", ['Ctrl+B'], "Main", "view-list-tree"),
    ("cm_FlatViewSel", "Flat view (selected directories)", ['Ctrl+Shift+B'], "Main", "view-list-tree"),
    ("cm_TreeView", "Tree view", ['Ctrl+Shift+F8'], "Main", "view-tree"),
    ("cm_QuickView", "Quick view (preview)", ['Meta+Q'], "Main", "document-preview"),
    ("cm_ListView", "List view", [], "Main", "view-list-details"),
    ("cm_ShowHiddenFiles", "Toggle hidden files", ['Ctrl+H'], "Main", ""),
    ("cm_ShowSysFiles", "Toggle system files", ['Ctrl+.', 'Shift+Cmd+.'], "Main", ""),
    ("cm_HorizontalFilePanels", "Horizontal file panels", ['Ctrl+Shift+H'], "Main", ""),
    ("cm_SemanticFilter", "Semantic Filter", ['Alt+F7'], "Main", "system-search"),
    ("cm_QuickFilter", "Quick filter", [], "Main", ""),
    ("cm_SrcAllFiles", "Show all files", ['Ctrl+F10'], "Main", ""),
    ("cm_SrcUserDef", "Show custom files (by mask)", ['Ctrl+F11'], "Main", ""),
    ("cm_QuickSearch", "Quick search", ['Ctrl+S'], "Main", ""),
    ("cm_FileNameColor", "Set filename color", [], "Main", ""),
    ("cm_ArchiveView", "View as archive", [], "Main", ""),
    ("cm_VisitHomepage", "Visit homepage", [], "Main", ""),
    ("cm_ShowTabs", "Toggle tabs bar", [], "Main", ""),
    ("cm_ShowStatusBar", "Toggle status bar", [], "Main", ""),
    ("cm_VisButtonbar", "Show/Hide Toolbar", [], "Main", ""),
    ("cm_VisSystemStatus", "Toggle System Status on Toolbar", [], "Main", ""),
    ("cm_ShowCommandLine", "Toggle command line", [], "Main", ""),
    ("cm_ShowDriveButtons", "Toggle drive buttons", [], "Main", ""),
    ("cm_ShowMenuBar", "Toggle menu bar", [], "Main", ""),
    ("cm_ShowButtons", "Toggle buttons", [], "Main", ""),
    ("cm_ShowDirTree", "Toggle directory tree", [], "Main", ""),
    ("cm_ShowLog", "Show log window", [], "Main", ""),
    ("cm_ShowQuickFilter", "Toggle quick filter panel", [], "Main", ""),
    ("cm_TwoDrives", "Two drives view", [], "Main", ""),
    ("cm_VisKeyButtons", "Show function key buttons", [], "Main", ""),
    ("cm_VisSemanticCommand", "Show/Hide Semantic Command", [], "Main", ""),
    ("cm_HorizontalPanels", "Horizontal file panels", [], "Main", ""),
    ("cm_TreeViewBoth", "Tree View (Both Panels)", [], "Main", ""),
    ("cm_TreeViewSplit", "Tree View (Split)", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="View", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)
