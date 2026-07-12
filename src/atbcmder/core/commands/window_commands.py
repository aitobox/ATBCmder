"""
Window / tab commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_NewTab", "New tab", "Ctrl+T", "tab-new"),
    ("cm_NewTabLeft", "New tab in left panel", "", ""),
    ("cm_NewTabRight", "New tab in right panel", "", ""),
    ("cm_CloseTab", "Close tab", "Ctrl+W", "tab-close"),
    ("cm_CloseAllTabs", "Close all tabs", "", ""),
    ("cm_CloseOtherTabs", "Close other tabs", "", ""),
    ("cm_NextTab", "Next tab", "Ctrl+Tab", "go-next"),
    ("cm_PrevTab", "Previous tab", "Ctrl+Shift+Tab", "go-previous"),
    ("cm_ToggleBetweenPanels", "Toggle between panels", "Tab", ""),
    ("cm_ShowTabOptions", "Show tab options", "", ""),
    ("cm_NextTabCtrl", "Next tab (Ctrl)", "Ctrl+Tab", ""),
    ("cm_PrevTabCtrl", "Previous tab (Ctrl)", "Ctrl+Shift+Tab", ""),
    ("cm_MoveTabLeft", "Move tab to left", "", ""),
    ("cm_MoveTabRight", "Move tab to right", "", ""),
    ("cm_MoveTabToOtherPanel", "Move tab to other panel", "", ""),
    ("cm_OpenTab", "Open tab", "", ""),
    ("cm_OpenTabBarrier", "Open tab barrier", "", ""),
    ("cm_SaveTab", "Save tab", "", ""),
    ("cm_LoadTab", "Load saved tab", "", ""),
    ("cm_CopyTabToOtherPanel", "Copy tab to other panel", "", ""),
    ("cm_MaximizePanel", "Maximize panel", "", ""),
    ("cm_MaximizeWindow", "Maximize window", "", ""),
    ("cm_MinimizeWindow", "Minimize window", "", ""),
    ("cm_RestoreWindow", "Restore window", "", ""),
    ("cm_FullScreen", "Toggle full screen", "F11", "view-fullscreen"),
    ("cm_About", "About Double Commander", "", "help-about"),
    ("cm_Exit", "Exit application", "Alt+F4", "application-exit"),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Window", default_shortcut=shortcut, icon_name=icon)