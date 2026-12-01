"""
File operation commands — copy, move, delete, rename, mkdir, edit, view, pack, extract.
"""

from __future__ import annotations

import sys

from atbcmder.core.cmd_registry import CommandRegistry

# (id, description, shortcut, icon)
_COMMANDS = [
    ("cm_Copy", "Copy selected files", ['F5'], "Main", "edit-copy"),
    ("cm_CopySamePanel", "Copy to same panel", ['Shift+F5'], "Main", "edit-copy"),
    ("cm_Move", "Move selected files", ['F6'], "Main", "edit-cut"),
    ("cm_Delete", "Delete selected files", ['F8', 'Delete', 'Shift+Delete'], "Main", "edit-delete"),
    ("cm_Rename", "Rename selected file", [], "Main", "edit-rename"),
    ("cm_RenameOnly", "Rename selected file (inline)", ['F2', 'Shift+F6'], "Main", "edit-rename"),
    ("cm_MkDir", "Create directory", ['F7'], "Main", "folder-new"),
    ("cm_Edit", "Edit file", ['F4'], "Main", "document-edit"),
    ("cm_EditNew", "Create and edit new file", ['Shift+F4'], "Main", "document-new"),
    ("cm_View", "View file", ['F3'], "Main", "document-preview"),
    ("cm_InternalViewer", "View file with the built-in viewer", ['Shift+F3'], "Main", "document-preview"),
    ("cm_PackFiles", "Pack files into archive", ['Alt+F5'], "Main", "archive-insert"),
    ("cm_ExtractFiles", "Extract files from archive", ['Alt+F9'], "Main", "archive-extract"),
    ("cm_Wipe", "Securely delete (wipe)", ['Alt+Delete'], "FilePanel", "edit-delete-shred"),
    ("cm_HardLink", "Create hard link", [], "Main", ""),
    ("cm_SymLink", "Create symbolic link", [], "Main", ""),
    ("cm_SetFileProperties", "Properties / attributes", [], "Main", "document-properties"),
    ("cm_SetFileDate", "Set file date/time", [], "Main", ""),
    ("cm_CopyFullPath", "Copy full path to clipboard", [], "Main", ""),
    ("cm_CopyFileNameToClip", "Copy filename to clipboard", [], "Main", ""),
    ("cm_CopyFullFilePathToClip", "Copy full file path to clipboard", [], "Main", ""),
    ("cm_CopyFullNamesToClip", "Copy full names to clipboard", ['Ctrl+Shift+C'], "Main", ""),
    ("cm_CopyNamesToClip", "Copy names to clipboard", ['Ctrl+Shift+X'], "Main", ""),
    ("cm_CountDirContent", "Calculate space occupied by directories", ['Alt+Shift+Return', 'Alt+Shift+Enter'], "FilePanel", ""),
    ("cm_Open", "Open file/folder", ['Enter'], "Main", "document-open"),
    ("cm_Search", "Search files", ['Ctrl+F', 'Meta+F'] if sys.platform == 'darwin' else ['Ctrl+F'], "Main", "edit-find"),
    ("cm_OpenAssoc", "Open with associated program", [], "Main", ""),
    ("cm_QuickSearch", "Quick search in panel", ['Ctrl+S'], "Main", ""),
    ("cm_QuickFilter", "Quick filter in panel", [], "Main", ""),
    ("cm_CopyNoConfirm", "Copy without confirmation", [], "Main", ""),
    ("cm_MoveNoConfirm", "Move without confirmation", [], "Main", ""),
    ("cm_CompareContents", "Compare Contents", [], "Main", ""),
    # Alt+Enter opens File Properties, as in Double Commander (uglobs.pas); Change Attributes has no default.
    ("cm_FileProperties", "File Properties", ['Alt+Enter'], "Main", ""),
    ("cm_FileLinker", "Combine Files", [], "Main", ""),
    ("cm_FileSpliter", "Split File", [], "Main", ""),
    ("cm_CopyFileDetailsToClip", "Copy File Details", [], "Main", ""),
    ("cm_SaveFileDetailsToFile", "Save File Details to File", [], "Main", ""),
    ("cm_CopyNetNamesToClip", "Copy Network Names to Clipboard", [], "Main", ""),
    ("cm_OpenArchive", "Open Archive", [], "Main", ""),
    ("cm_TransferLeft", "Transfer to Left Panel", [], "Main", ""),
    ("cm_TransferRight", "Transfer to Right Panel", [], "Main", ""),
    ("cm_AddToStash", "Add to Stash", [], "Main", ""),
    ("cm_RemoveFromStash", "Remove from Stash", [], "Main", ""),
    ("cm_EmptyStash", "Empty Stash", [], "Main", ""),
    ("cm_Share", "Share...", [], "Main", ""),
    ("cm_AirDrop", "AirDrop...", [], "Main", ""),
    ("cm_RevealInSystemFileManager", "Reveal in Finder", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="File", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)
