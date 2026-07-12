"""
File operation commands — copy, move, delete, rename, mkdir, edit, view, pack, extract.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

# (id, description, shortcut, icon)
_COMMANDS = [
    ("cm_Copy", "Copy selected files", "F5", "edit-copy"),
    ("cm_Move", "Move selected files", "F6", "edit-cut"),
    ("cm_Delete", "Delete selected files", "F8", "edit-delete"),
    ("cm_Rename", "Rename selected file", "F2", "edit-rename"),
    ("cm_MkDir", "Create directory", "F7", "folder-new"),
    ("cm_Edit", "Edit file", "F4", "document-edit"),
    ("cm_View", "View file", "F3", "document-preview"),
    ("cm_PackFiles", "Pack files into archive", "Alt+F5", "archive-insert"),
    ("cm_ExtractFiles", "Extract files from archive", "Alt+F6", "archive-extract"),
    ("cm_Wipe", "Securely delete (wipe)", "Alt+Del", "edit-delete-shred"),
    ("cm_HardLink", "Create hard link", "", ""),
    ("cm_SymLink", "Create symbolic link", "", ""),
    ("cm_SetFileProperties", "Properties / attributes", "Alt+Enter", "document-properties"),
    ("cm_SetFileDate", "Set file date/time", "", ""),
    ("cm_ApplyFileCommand", "Apply shell command to file", "", ""),
    ("cm_CopyFullPath", "Copy full path to clipboard", "", ""),
    ("cm_CopyFileNameToClip", "Copy filename to clipboard", "", ""),
    ("cm_CopyFullFilePathToClip", "Copy full file path to clipboard", "", ""),
    ("cm_Open", "Open file/folder", "Enter", "document-open"),
    ("cm_OpenAssoc", "Open with associated program", "", ""),
    ("cm_ExecuteShellCommand", "Execute shell command", "", ""),
    ("cm_QuickSearch", "Quick search in panel", "", ""),
    ("cm_QuickFilter", "Quick filter in panel", "", ""),
    ("cm_CopyNoConfirm", "Copy without confirmation", "", ""),
    ("cm_MoveNoConfirm", "Move without confirmation", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="File", default_shortcut=shortcut, icon_name=icon)