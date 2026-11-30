"""
Panel navigation commands.
"""

from __future__ import annotations


from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_Refresh", "Refresh panel", ['F9', 'Ctrl+R'], "Main", "view-refresh"),
    ("cm_ChangeDir", "Change directory", [], "Main", ""),
    ("cm_Drives", "Show drive list", ['Alt+D'], "Main", "drive-harddisk"),
    ("cm_LeftOpenDrives", "Open drive list on left panel", ['Alt+F1'], "Main", "drive-harddisk"),
    ("cm_RightOpenDrives", "Open drive list on right panel", ['Alt+F2'], "Main", "drive-harddisk"),
    ("cm_GoToRoot", "Go to root directory", ['\\'], "Main", ""),
    ("cm_GoToParent", "Go to parent directory", [], "Main", "go-up"),
    ("cm_GoToHome", "Go to home directory", ['Alt+Home'], "Main", "go-home"),
    ("cm_GoToFirst", "Go to first file", ['Home'], "Main", ""),
    ("cm_GoToLast", "Go to last file", ['End'], "Main", ""),
    ("cm_GoToNext", "Go to next file", [], "Main", ""),
    ("cm_GoToPrev", "Go to previous file", [], "Main", ""),
    ("cm_GoToUp", "Navigate up", [], "Main", ""),
    ("cm_GoToNextDrive", "Go to next drive", [], "Main", ""),
    ("cm_GoToPrevDrive", "Go to previous drive", [], "Main", ""),
    ("cm_ChangeDirToHome", "Change to home directory", ['Ctrl+Shift+Home'], "FilePanel", ""),
    ("cm_EditPath", "Enter full path and go", ['Ctrl+Shift+G'], "Main", ""),
    ("cm_ChangeDirToParent", "Change to parent", ['Ctrl+PgUp', 'Cmd+Up', 'Backspace'], "Main", ""),
    ("cm_ChangeDirToRoot", "Change to root", ['Ctrl+\\'], "Main", ""),
    ("cm_DirHistory", "Show directory history", ['Alt+Down', 'Ctrl+Down'], "Main", ""),
    ("cm_DirHotList", "Show directory hotlist", ['Ctrl+D'], "Main", ""),
    ("cm_ConfigDirHotList", "Configure directory hotlist", ['Ctrl+Alt+D'], "Main", ""),
    ("cm_ViewHistoryPrev", "Navigate history back", ['Alt+Left', 'Cmd+['], "Main", "go-previous"),
    ("cm_ViewHistoryNext", "Navigate history forward", ['Alt+Right', 'Cmd+]'], "Main", "go-next"),
    ("cm_AddDirToHotlist", "Add current dir to hotlist", [], "Main", ""),
    ("cm_OpenDrive", "Open drive", [], "Main", ""),
    ("cm_Exchange", "Exchange left/right panels", ['Ctrl+U'], "Main", ""),
    ("cm_TargetEqualSource", "Target = source directory", ['Ctrl+Left', 'Ctrl+Right', 'Alt+Z'], "Main", ""),
    ("cm_SyncSlaveDir", "Sync target dir with source", [], "Main", ""),
    ("cm_AddPathToCmdLine", "Add path to command line", ['Ctrl+P'], "Main", ""),
    ("cm_FocusCmdLine", "Focus command line", ['Shift+F2'], "Main", ""),
    ("cm_ShowCmdLineHistory", "Show command line history", ['Alt+F8'], "Main", ""),
    ("cm_ShowTabsList", "Show tabs list", ['Ctrl+Shift+L'], "Main", ""),
    ("cm_CalculateSpace", "Calculate selected directory space", ['Ctrl+L'], "Main", ""),
    ("cm_MultiRename", "Multi-rename tool", ['Ctrl+M'], "Main", ""),
    ("cm_LeftOpen", "Open in left panel", [], "Main", ""),
    ("cm_RightOpen", "Open in right panel", [], "Main", ""),
    ("cm_SetCurDir", "Set current directory", [], "Main", ""),
    ("cm_FocusSwap", "Swap focus between panels", [], "Main", ""),
    ("cm_SwitchPanel", "Swap focus between panels (alias)", ['Tab'], "Main", ""),
    ("cm_OpenPathFromHistory", "Open path from history", [], "Main", ""),
    ("cm_SyncChangeDir", "Synchronous Navigation", [], "Main", ""),
    ("cm_FocusTreeView", "Focus Folder Tree", [], "Main", ""),
    ("cm_SwitchIgnoreList", "Toggle Ignore List", [], "Main", ""),
    ("cm_Eject", "Eject Volume", [], "Main", ""),
    ("cm_OpeniCloud", "Open iCloud Drive", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Panel", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)