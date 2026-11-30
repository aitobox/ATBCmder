"""
Window / tab commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_NewTab", "New tab", ['Ctrl+T'], "Main", "tab-new"),
    ("cm_NewTabLeft", "New tab in left panel", [], "Main", ""),
    ("cm_NewTabRight", "New tab in right panel", [], "Main", ""),
    ("cm_CloseTab", "Close tab", ['Ctrl+W'], "Main", "tab-close"),
    ("cm_CloseAllTabs", "Close all tabs", [], "Main", ""),
    ("cm_CloseOtherTabs", "Close other tabs", [], "Main", ""),
    ("cm_NextTab", "Next tab", ['Meta+Tab', 'Ctrl+Tab'], "Main", "go-next"),
    ("cm_PrevTab", "Previous tab", ['Meta+Shift+Tab', 'Ctrl+Shift+Tab'], "Main", "go-previous"),
    ("cm_ToggleBetweenPanels", "Toggle between panels", [], "Main", ""),
    ("cm_ShowTabOptions", "Show tab options", [], "Main", ""),
    ("cm_NextTabCtrl", "Next tab (Ctrl)", [], "Main", ""),
    ("cm_PrevTabCtrl", "Previous tab (Ctrl)", [], "Main", ""),
    ("cm_MoveTabLeft", "Move tab to left", [], "Main", ""),
    ("cm_MoveTabRight", "Move tab to right", [], "Main", ""),
    ("cm_MoveTabToOtherPanel", "Move tab to other panel", [], "Main", ""),
    ("cm_OpenTab", "Open tab", [], "Main", ""),
    ("cm_SaveTab", "Save tab", [], "Main", ""),
    ("cm_LoadTab", "Load saved tab", [], "Main", ""),
    ("cm_CopyTabToOtherPanel", "Copy tab to other panel", [], "Main", ""),
    ("cm_SaveFavoriteTabs", "Save current tabs to a New Favorite Tabs", ['Ctrl+Shift+D', 'Meta+Shift+D'], "Main", "bookmark-new"),
    ("cm_LoadFavoriteTabs", "Load tabs from Favorite Tabs", [], "Main", ""),
    ("cm_ResaveFavoriteTabs", "Resave on the last Favorite Tabs loaded", [], "Main", ""),
    ("cm_ReloadFavoriteTabs", "Reload the last Favorite Tabs loaded", [], "Main", ""),
    ("cm_ConfigFavoriteTabs", "Configuration of Favorite Tabs", [], "Main", ""),
    ("cm_MaximizePanel", "Maximize panel", [], "Main", ""),
    ("cm_MaximizeWindow", "Maximize window", [], "Main", ""),
    ("cm_MinimizeWindow", "Minimize window", [], "Main", ""),
    ("cm_RestoreWindow", "Restore window", [], "Main", ""),
    ("cm_FullScreen", "Toggle full screen", ['F11'], "Main", "view-fullscreen"),
    ("cm_SystemStatus", "System status monitor", ['Ctrl+Shift+M', 'Meta+Shift+M'], "Main", "utilities-system-monitor"),
    ("cm_DiskUsageAnalyzer", "Disk usage analyzer", [], "Main", "drive-harddisk"),
    ("cm_RecentChanges", "View Recently Modified Files/Folders...", [], "Main", "edit-find"),
    ("cm_CleanSystem", "Clean system files", [], "Main", "edit-clear"),
    ("cm_UninstallApp", "Uninstall application", ['Ctrl+Shift+U', 'Meta+Shift+U'], "Main", "system-software-install"),
    ("cm_License", "License and Registration", [], "Main", "dialog-password"),
    ("cm_About", "About ATBCmder", [], "Main", "help-about"),
    # Cmd+Q is the macOS quit key; the DC keys stay for the function key bar.
    ("cm_Exit", "Exit application", ['F10', 'Alt+F4', 'Alt+X', 'Cmd+Q'], "Main", "application-exit"),
    ("cm_RenameTab", "Rename Tab", [], "Main", ""),
    ("cm_OpenDirInNewTab", "Open Current Directory in New Tab", [], "Main", ""),
    ("cm_CloseDuplicateTabs", "Close Duplicate Tabs", [], "Main", ""),
    ("cm_CopyAllTabsToOpposite", "Copy All Tabs to Opposite Panel", [], "Main", ""),
    ("cm_ToggleLockTab", "Lock / Unlock Tab", ['Ctrl+K'], "Main", ""),
    ("cm_SetTabOptionNormal", "Unlock tab", [], "Main", ""),
    ("cm_SetTabOptionLock", "Lock this tab", [], "Main", ""),
    ("cm_SetTabOptionLockWithSubdirs", "Locked, but directory changes allowed", [], "Main", ""),
    ("cm_SetTabOptionLockNoNavigation", "Lock tab (no navigation)", [], "Main", ""),
    ("cm_ContextMenu", "Show Context Menu", [], "Main", ""),
    ("cm_SetAllTabsOptionNormal", "Unlock All Tabs", [], "Main", ""),
    ("cm_SetAllTabsOptionDirsInNewTab", "Lock All Tabs", [], "Main", ""),
    ("cm_SetAllTabsOptionPathLocked", "Lock All Tabs, No Folder Changes", [], "Main", ""),
    ("cm_SetAllTabsOptionPathResets", "Lock All Tabs, Folder Changes Allowed", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Window", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)
