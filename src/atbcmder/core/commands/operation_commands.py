"""
File operation tool commands — split, combine, sync, checksum, multi-rename.
"""

from __future__ import annotations

import sys

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_Split", "Split file", ['Alt+F6'], "Main", "edit-cut"),
    ("cm_Combine", "Combine split files", [], "Main", ""),
    ("cm_CalculateChecksum", "Calculate checksum", ['Ctrl+X'], "Main", ""),
    ("cm_VerifyChecksum", "Verify checksum", [], "Main", ""),
    ("cm_SyncDirs", "Synchronize directories", ['Shift+F12'], "Main", "folder-sync"),
    ("cm_MultiRename", "Multi-rename tool", ['Ctrl+M'], "Main", "edit-rename"),
    ("cm_FileSearch", "Search for files", ['Ctrl+F', 'Meta+F'] if sys.platform == 'darwin' else ['Ctrl+F'], "Main", "edit-find"),
    ("cm_SearchInFiles", "Search in files", [], "Main", ""),
    ("cm_DiskBenchmark", "Disk benchmark", [], "Main", ""),
    ("cm_FileLink", "Create file link", [], "Main", ""),
    ("cm_CompareFiles", "Compare files by content", ['Meta+Shift+F12'], "Main", "document-compare"),
    ("cm_CompareByContent", "Compare by content", ['Meta+Shift+F12'], "Main", "document-compare"),
    ("cm_FileDiff", "Compare files", ['Meta+Shift+F12'], "Main", "document-compare"),
    ("cm_CopyNamesToClip", "Copy names to clipboard", ['Ctrl+Shift+X'], "Main", ""),
    ("cm_CopyFullNamesToClip", "Copy full names to clipboard", ['Ctrl+Shift+C'], "Main", ""),
    ("cm_RuntimeProperties", "Runtime properties", [], "Main", ""),
    ("cm_OperationsLog", "Show operations log", [], "Main", ""),
    ("cm_ShowSysInfo", "Show system info", [], "Main", ""),
    ("cm_RunTerm", "Run Terminal", ['Ctrl+J'], "Main", "utilities-terminal"),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Operations", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)