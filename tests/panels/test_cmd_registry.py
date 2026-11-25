"""
Tests for complemented default shortcuts in command registry.
"""

import pytest
from atbcmder.core.cmd_registry import get_registry, reset_registry


def test_complemented_default_shortcuts():
    reset_registry()
    reg = get_registry()

    # Check cm_RenameOnly
    info = reg.get_info("cm_RenameOnly")
    assert info is not None
    assert "F2" in info.default_shortcuts
    assert "Shift+F6" in info.default_shortcuts

    # Check cm_ShowCmdLineHistory
    info = reg.get_info("cm_ShowCmdLineHistory")
    assert info is not None
    assert "Alt+F8" in info.default_shortcuts or "Ctrl+Down" in info.default_shortcuts

    # Check cm_BriefView
    info = reg.get_info("cm_BriefView")
    assert info is not None
    assert "Ctrl+F1" in info.default_shortcuts

    # Check cm_ColumnsView
    info = reg.get_info("cm_ColumnsView")
    assert info is not None
    assert "Ctrl+F2" in info.default_shortcuts

    # Check cm_ThumbnailsView
    info = reg.get_info("cm_ThumbnailsView")
    assert info is not None
    assert "Ctrl+Shift+F1" in info.default_shortcuts

    # Check cm_FlatView
    info = reg.get_info("cm_FlatView")
    assert info is not None
    assert "Ctrl+B" in info.default_shortcuts

    # Check cm_FlatViewSel
    info = reg.get_info("cm_FlatViewSel")
    assert info is not None
    assert "Ctrl+Shift+B" in info.default_shortcuts

    # Check cm_ShowSysFiles
    info = reg.get_info("cm_ShowSysFiles")
    assert info is not None
    assert "Ctrl+." in info.default_shortcuts

    # Check cm_CopyFullNamesToClip
    info = reg.get_info("cm_CopyFullNamesToClip")
    assert info is not None
    assert "Ctrl+Shift+C" in info.default_shortcuts

    # Check cm_CopyNamesToClip
    info = reg.get_info("cm_CopyNamesToClip")
    assert info is not None
    assert "Ctrl+Shift+X" in info.default_shortcuts

    # Check cm_CountDirContent
    info = reg.get_info("cm_CountDirContent")
    assert info is not None
    # Main-keyboard Return (⌥⇧↩) is primary; keypad Enter (⌥⇧⌅) stays as alternate
    assert info.default_shortcuts[0] == "Alt+Shift+Return"
    assert "Alt+Shift+Enter" in info.default_shortcuts

    # Check cm_ShowTabsList
    info = reg.get_info("cm_ShowTabsList")
    assert info is not None
    assert "Ctrl+Shift+L" in info.default_shortcuts

    # Check cm_Delete primary and secondary shortcuts
    info = reg.get_info("cm_Delete")
    assert info is not None
    assert info.default_shortcuts[0] == "F8"
    assert info.default_shortcuts[-1] == "Shift+Delete"

    # Check cm_RenameOnly primary and secondary shortcuts
    info = reg.get_info("cm_RenameOnly")
    assert info is not None
    assert info.default_shortcuts[0] == "F2"
    assert info.default_shortcuts[-1] == "Shift+F6"

    # Check cm_ViewHistoryPrev primary and secondary shortcuts
    info = reg.get_info("cm_ViewHistoryPrev")
    assert info is not None
    assert info.default_shortcuts[0] == "Alt+Left"
    assert info.default_shortcuts[-1] in ("Cmd+[", "Ctrl+[")

    # Check cm_ViewHistoryNext primary and secondary shortcuts
    info = reg.get_info("cm_ViewHistoryNext")
    assert info is not None
    assert info.default_shortcuts[0] == "Alt+Right"
    assert info.default_shortcuts[-1] in ("Cmd+]", "Ctrl+]")

    # Check cm_ChangeDirToParent primary and secondary shortcuts
    info = reg.get_info("cm_ChangeDirToParent")
    assert info is not None
    assert info.default_shortcuts[0] == "Ctrl+PgUp"
    assert info.default_shortcuts[-1] == "Backspace"

    # Check new user added default shortcuts
    info = reg.get_info("cm_LeftOpenDrives")
    assert info is not None and "Alt+F1" in info.default_shortcuts

    info = reg.get_info("cm_RightOpenDrives")
    assert info is not None and "Alt+F2" in info.default_shortcuts

    info = reg.get_info("cm_SyncDirs")
    assert info is not None and "Shift+F12" in info.default_shortcuts

    info = reg.get_info("cm_CompareFiles")
    assert info is not None and "Meta+Shift+F12" in info.default_shortcuts

    info = reg.get_info("cm_NextTab")
    assert info is not None and "Meta+Tab" in info.default_shortcuts

    info = reg.get_info("cm_PrevTab")
    assert info is not None and "Meta+Shift+Tab" in info.default_shortcuts




