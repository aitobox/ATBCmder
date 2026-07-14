"""
File operation tool commands — split, combine, sync, checksum, multi-rename.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_Split", "Split file", "Alt+F6", "edit-cut"),
    ("cm_Combine", "Combine split files", "Alt+F7", ""),
    ("cm_CalculateChecksum", "Calculate checksum", "Ctrl+X", ""),
    ("cm_VerifyChecksum", "Verify checksum", "", ""),
    ("cm_SyncDirs", "Synchronize directories", "", "folder-sync"),
    ("cm_MultiRename", "Multi-rename tool", "Ctrl+M", "edit-rename"),
    ("cm_FileSearch", "Search for files", "Alt+F7", "edit-find"),
    ("cm_SearchInFiles", "Search in files", "", ""),
    ("cm_DiskBenchmark", "Disk benchmark", "", ""),
    ("cm_FileLink", "Create file link", "", ""),
    ("cm_CompareByContent", "Compare by content", "", ""),
    ("cm_FileDiff", "Compare files", "", ""),
    ("cm_CopyNamesToClip", "Copy names to clipboard", "", ""),
    ("cm_CopyFullNamesToClip", "Copy full names to clipboard", "", ""),
    ("cm_RuntimeProperties", "Runtime properties", "", ""),
    ("cm_OperationsLog", "Show operations log", "", ""),
    ("cm_ShowSysInfo", "Show system info", "", ""),
    ("cm_RunTerm", "Run Terminal", "Ctrl+J", "utilities-terminal"),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Operations", default_shortcut=shortcut, icon_name=icon)