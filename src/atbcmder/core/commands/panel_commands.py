"""
Panel navigation commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_Refresh", "Refresh panel", "Ctrl+R", "view-refresh"),
    ("cm_ChangeDir", "Change directory", "", ""),
    ("cm_Drives", "Show drive list", "Alt+D", "drive-harddisk"),
    ("cm_GoToRoot", "Go to root directory", "\\", ""),
    ("cm_GoToParent", "Go to parent directory", "Backspace", "go-up"),
    ("cm_GoToHome", "Go to home directory", "Alt+Home", "go-home"),
    ("cm_GoToFirst", "Go to first file", "Home", ""),
    ("cm_GoToLast", "Go to last file", "End", ""),
    ("cm_GoToNext", "Go to next file", "", ""),
    ("cm_GoToPrev", "Go to previous file", "", ""),
    ("cm_GoToUp", "Navigate up", "", ""),
    ("cm_GoToNextDrive", "Go to next drive", "", ""),
    ("cm_GoToPrevDrive", "Go to previous drive", "", ""),
    ("cm_ChangeDirToHome", "Change to home directory", "", ""),
    ("cm_ChangeDirToParent", "Change to parent", "", ""),
    ("cm_ChangeDirToRoot", "Change to root", "", ""),
    ("cm_DirHistory", "Show directory history", "Alt+Down", ""),
    ("cm_DirHotList", "Show directory hotlist", "Ctrl+D", ""),
    ("cm_AddDirToHotlist", "Add current dir to hotlist", "", ""),
    ("cm_OpenDrive", "Open drive", "", ""),
    ("cm_Exchange", "Exchange left/right panels", "Ctrl+U", ""),
    ("cm_TargetEqualSource", "Target = source directory", "", ""),
    ("cm_SyncSlaveDir", "Sync target dir with source", "", ""),
    ("cm_AddPathToCmdLine", "Add path to command line", "", ""),
    ("cm_FocusCmdLine", "Focus command line", "Ctrl+Enter", ""),
    ("cm_FocusOn safest", "Focus on safest", "", ""),
    ("cm_LeftOpen", "Open in left panel", "", ""),
    ("cm_RightOpen", "Open in right panel", "", ""),
    ("cm_SetCurDir", "Set current directory", "", ""),
    ("cm_FocusSwap", "Swap focus between panels", "Tab", ""),
    ("cm_OpenPathFromHistory", "Open path from history", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Panel", default_shortcut=shortcut, icon_name=icon)