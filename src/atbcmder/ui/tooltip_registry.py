"""Central tooltip and documentation link metadata registry."""
from __future__ import annotations

import logging
import sys
from typing import NamedTuple, Optional

from atbcmder.core.i18n import current_language, tr

logger = logging.getLogger(__name__)


class TooltipData(NamedTuple):
    title: str
    description: str
    shortcut: str
    doc_url: str


def _shortcut(mac: str, other: str) -> str:
    """Return platform-appropriate shortcut glyphs for badge display."""
    return mac if sys.platform == "darwin" else other


def _function_key_shortcut(key: str) -> str:
    """Keep the Mac keyboard alternative in the shared shortcut badge."""
    return f"{key} / Fn+{key}" if sys.platform == "darwin" else key


def _build_definitions() -> dict[str, TooltipData]:
    base_url = "https://cmder.aitobox.com"
    return {
        # Fx bar
        "fkey_F3": TooltipData(
            title=tr("View File"),
            description=tr("Open selected file in read-only viewer. Supports syntax highlighting, hex, images, markdown, and audio preview."),
            shortcut=_function_key_shortcut("F3"),
            doc_url=f"{base_url}/docs/features#viewer",
        ),
        "fkey_F4": TooltipData(
            title=tr("Edit File"),
            description=tr("Open selected file in built-in code and text editor with search/replace, line numbers, and multi-tab editing."),
            shortcut=_function_key_shortcut("F4"),
            doc_url=f"{base_url}/docs/features#editor",
        ),
        "fkey_F5": TooltipData(
            title=tr("Copy Files"),
            description=tr("Copy selected files and folders to the opposite panel or a custom target with background queue."),
            shortcut=_function_key_shortcut("F5"),
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F6": TooltipData(
            title=tr("Move / Rename"),
            description=tr("Move selected items to the opposite panel, or rename in-place without copying data across disks."),
            shortcut=_function_key_shortcut("F6"),
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F7": TooltipData(
            title=tr("Create Directory"),
            description=tr("Create one or multiple nested directories at the current path."),
            shortcut=_function_key_shortcut("F7"),
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F8": TooltipData(
            title=tr("Delete Files"),
            description=tr("Move selected files to the system Trash. Hold Shift to permanently delete."),
            shortcut=_function_key_shortcut("F8"),
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F9": TooltipData(
            title=tr("Refresh List"),
            description=tr("Reload directory contents, file attributes, and disk storage stats."),
            shortcut=_function_key_shortcut("F9"),
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "fkey_F10": TooltipData(
            title=tr("Exit ATBCmder"),
            description=tr("Save active tabs, open directories, and window layout, then cleanly quit the application."),
            shortcut=_function_key_shortcut("F10"),
            doc_url=f"{base_url}/docs",
        ),
        # Main Toolbar
        "cm_EditPath": TooltipData(
            title=tr("Enter Full Path and Go"),
            description=tr("Switch the path bar to text input mode so you can type or paste a full path and press Enter to jump."),
            shortcut=_shortcut("⌘⇧G", "Ctrl+Shift+G"),
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "cm_ChangeDirToParent": TooltipData(
            title=tr("Parent Directory"),
            description=tr("Navigate up one level in the folder hierarchy."),
            shortcut="Backspace",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "cm_ChangeDirToHome": TooltipData(
            title=tr("Home Directory"),
            description=tr("Jump directly to the current user's home folder (~)."),
            shortcut=_shortcut("⌘⇧Home", "Ctrl+Shift+Home"),
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "cm_ChangeDirToRoot": TooltipData(
            title=tr("Root Directory"),
            description=tr("Jump directly to the system root volume (/ )."),
            shortcut=_shortcut("⌘\\", "Ctrl+\\"),
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "cm_BriefView": TooltipData(
            title=tr("Brief View"),
            description=tr("Display items in a compact multi-column list layout."),
            shortcut=_shortcut("⌘F1", "Ctrl+F1"),
            doc_url=f"{base_url}/docs/features#views",
        ),
        "cm_ColumnsView": TooltipData(
            title=tr("Detailed Columns"),
            description=tr("Display full file metadata including size, modification date, and permissions."),
            shortcut=_shortcut("⌘F2", "Ctrl+F2"),
            doc_url=f"{base_url}/docs/features#views",
        ),
        "cm_ThumbnailsView": TooltipData(
            title=tr("Thumbnails View"),
            description=tr("Display photo and media thumbnails in an adaptive grid."),
            shortcut=_shortcut("⌘⇧F1", "Ctrl+Shift+F1"),
            doc_url=f"{base_url}/docs/features#views",
        ),
        "cm_Search": TooltipData(
            title=tr("Search Files"),
            description=tr("Find files by filename pattern, regex, text content, file size, or modified dates."),
            shortcut=_shortcut("⌘F", "Ctrl+F"),
            doc_url=f"{base_url}/docs/features#search",
        ),
        "cm_MultiRename": TooltipData(
            title=tr("Multi-Rename Tool"),
            description=tr("Batch rename multiple files using numbered sequences, string replacements, and regex patterns."),
            shortcut=_shortcut("⌘M", "Ctrl+M"),
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "cm_PackFiles": TooltipData(
            title=tr("Pack Files"),
            description=tr("Compress selected items into ZIP, 7z, TAR, GZ, or RAR archives."),
            shortcut=_shortcut("⌥F5", "Alt+F5"),
            doc_url=f"{base_url}/docs/features#archives",
        ),
        "cm_ExtractFiles": TooltipData(
            title=tr("Extract Files"),
            description=tr("Unpack archive contents into the active or opposite panel."),
            shortcut=_shortcut("⌥F9", "Alt+F9"),
            doc_url=f"{base_url}/docs/features#archives",
        ),
        "cm_CompareDirs": TooltipData(
            title=tr("Compare Directories"),
            description=tr("Highlight missing, extra, and modified files between the left and right panels."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "cm_Options": TooltipData(
            title=tr("Preferences"),
            description=tr("Configure appearance, keyboard shortcuts, file associations, and plugin extensions."),
            shortcut=_shortcut("⌘,", "Ctrl+,"),
            doc_url=f"{base_url}/docs/features#config",
        ),
        # Core Toolbar & Operations Commands
        "cm_Exchange": TooltipData(
            title=tr("Exchange Panels"),
            description=tr("Swap directories, tabs, and selection state between left and right panels."),
            shortcut=_shortcut("⌘U", "Ctrl+U"),
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "cm_Refresh": TooltipData(
            title=tr("Refresh Panel"),
            description=tr("Reload current directory listing, file sizes, and storage information."),
            shortcut="F9",
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "cm_FlatView": TooltipData(
            title=tr("Flat View"),
            description=tr("Display all files from the current folder and its subfolders in a single flat list."),
            shortcut=_shortcut("⌘B", "Ctrl+B"),
            doc_url=f"{base_url}/docs/features#views",
        ),
        "cm_SyncDirs": TooltipData(
            title=tr("Synchronize Directories"),
            description=tr("Compare and synchronize files and subdirectories between left and right panels."),
            shortcut=_shortcut("⇧F12", "Shift+F12"),
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "cm_TargetEqualSource": TooltipData(
            title=tr("Target Equal Source"),
            description=tr("Synchronize the opposite panel directory to match the current active panel."),
            shortcut=_shortcut("⌘←", "Ctrl+Left"),
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "cm_RunTerm": TooltipData(
            title=tr("Open Terminal"),
            description=tr("Open system terminal emulator at current directory path."),
            shortcut=_shortcut("⌘J", "Ctrl+J"),
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "cm_Copy": TooltipData(
            title=tr("Copy Files"),
            description=tr("Copy selected files and folders to destination panel."),
            shortcut="F5",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "cm_Move": TooltipData(
            title=tr("Move Files"),
            description=tr("Move selected files and folders to destination panel."),
            shortcut="F6",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "cm_Delete": TooltipData(
            title=tr("Delete Files"),
            description=tr("Delete selected files and folders."),
            shortcut="F8",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "cm_Rename": TooltipData(
            title=tr("Rename File"),
            description=tr("Rename selected file or folder in place."),
            shortcut=_shortcut("⇧F6", "Shift+F6"),
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "cm_MkDir": TooltipData(
            title=tr("Create Directory"),
            description=tr("Create a new directory at the current path."),
            shortcut="F7",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "cm_View": TooltipData(
            title=tr("View File"),
            description=tr("Open selected file in viewer."),
            shortcut="F3",
            doc_url=f"{base_url}/docs/features#viewer",
        ),
        "cm_Edit": TooltipData(
            title=tr("Edit File"),
            description=tr("Open selected file in editor."),
            shortcut="F4",
            doc_url=f"{base_url}/docs/features#editor",
        ),
        "cm_FileProperties": TooltipData(
            title=tr("File Properties"),
            description=tr("Show detailed file attributes and permissions."),
            shortcut=_shortcut("⌥↩", "Alt+Enter"),
            doc_url=f"{base_url}/docs/features#tools",
        ),
        # Middle Toolbar & Breadcrumbs
        "mid_equal": TooltipData(
            title=tr("Sync Paths"),
            description=tr("Synchronize the opposite panel's directory into the current active panel."),
            shortcut="=",
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "mid_swap": TooltipData(
            title=tr("Swap Panels"),
            description=tr("Exchange directories, tabs, and selection state between left and right panels."),
            shortcut=_shortcut("⌘U", "Ctrl+U"),
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "breadcrumb_seg": TooltipData(
            title=tr("Directory Segment"),
            description=tr("Jump directly to this folder level. Right-click to copy path or open terminal."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "drive_button": TooltipData(
            title=tr("Mounted Volume"),
            description=tr("Switch the panel to this mounted disk or volume. Displays free space indicator."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        # Dialog Controls (Search, Multi-Rename, Archive, Sync)
        "dlg_search_start": TooltipData(
            title=tr("Start Search"),
            description=tr("Begin searching for files matching the specified criteria in the selected directories."),
            shortcut="Enter",
            doc_url=f"{base_url}/docs/features#search",
        ),
        "dlg_search_deep": TooltipData(
            title=tr("Deep Scan"),
            description=tr("Perform comprehensive content inspection and indexing across subdirectories."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#search",
        ),
        "dlg_search_feed": TooltipData(
            title=tr("Feed to Listbox"),
            description=tr("Send all search results into the active file panel as a virtual search result list."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#search",
        ),
        "dlg_mrename_start": TooltipData(
            title=tr("Start Rename"),
            description=tr("Execute batch renaming across all files according to current pattern and replacement rules."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "dlg_archive_start": TooltipData(
            title=tr("Start Archive Operation"),
            description=tr("Begin compressing files into the chosen archive format or extracting selected archives."),
            shortcut="Enter",
            doc_url=f"{base_url}/docs/features#archives",
        ),
        "dlg_sync_compare": TooltipData(
            title=tr("Compare Directories"),
            description=tr("Scan both directories to detect new, missing, identical, and modified files."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "dlg_sync_sync": TooltipData(
            title=tr("Synchronize Files"),
            description=tr("Transfer, update, and delete files to mirror or synchronize directories based on comparison results."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#tools",
        ),
    }


TOOLTIP_DEFINITIONS: dict[str, TooltipData] = _build_definitions()
_DEFS_CACHE: dict[tuple[str, bool], dict[str, TooltipData]] = {}


def _get_definitions() -> dict[str, TooltipData]:
    key = (current_language(), sys.platform == "darwin")
    cached = _DEFS_CACHE.get(key)
    if cached is None:
        cached = _build_definitions()
        _DEFS_CACHE[key] = cached
    return cached

ALIASES: dict[str, str] = {
    "cm_FileSearch": "cm_Search",
    "cm_SetFileProperties": "cm_FileProperties",
    "cm_RenameOnly": "cm_Rename",
    "cm_CompareDirectories": "cm_CompareDirs",
    "cm_HorizontalFilePanels": "cm_HorizontalPanels",
}


def format_badge_shortcut(shortcut: str) -> str:
    """Format shortcut string for badge display in platform-appropriate notation."""
    if not shortcut:
        return ""
    if "/" in shortcut:
        left, right = (part.strip() for part in shortcut.split("/", 1))
        if sys.platform == "darwin":
            return left
        if any(sym in left for sym in ("⌘", "⌥", "⇧", "↩", "←")) and right:
            return right
        return left
    try:
        from atbcmder.utils.shortcut_formatter import _parse_shortcut_chord
        parsed = _parse_shortcut_chord(shortcut)
        if parsed:
            win_str, mac_sym, _ = parsed
            return (mac_sym or win_str) if sys.platform == "darwin" else (win_str or shortcut)
    except Exception as exc:  # Show the shortcut string unformatted.
        logger.debug("Failed to parse shortcut chord %r: %s", shortcut, exc)
    return shortcut


def get_tooltip_data(key: str, fallback: bool = True) -> Optional[TooltipData]:
    """Retrieve tooltip metadata by key. Re-evaluates translations dynamically.

    If key is not in static definitions and fallback=True, dynamically constructs
    TooltipData from CommandRegistry and HotkeyManager.
    """
    if not key:
        return None

    canonical_key = ALIASES.get(key, key)
    defs = _get_definitions()
    data = defs.get(canonical_key)
    if data is None and canonical_key != key:
        data = defs.get(key)

    if data is not None:
        if data.shortcut:
            return data
        # If static data has empty shortcut, check HotkeyManager for live binding
        try:
            from atbcmder.core.cmd_registry import get_registry
            from atbcmder.core.hotkeys import HotkeyManager

            reg = get_registry()
            info = reg.get_info(canonical_key) or reg.get_info(key)
            hk_mgr = HotkeyManager()
            ctx = info.hotkey_context if info else "Main"
            keys = hk_mgr.keys_for_command(canonical_key, ctx) or hk_mgr.keys_for_command(key, ctx)
            if not keys and ctx != "Main":
                keys = hk_mgr.keys_for_command(canonical_key, "Main") or hk_mgr.keys_for_command(key, "Main")
            if not keys and ctx != "FilePanel":
                keys = hk_mgr.keys_for_command(canonical_key, "FilePanel") or hk_mgr.keys_for_command(key, "FilePanel")
            if keys:
                return TooltipData(
                    title=data.title,
                    description=data.description,
                    shortcut=format_badge_shortcut(keys[0]),
                    doc_url=data.doc_url,
                )
        except Exception as exc:  # Keep the static tooltip without a live badge.
            logger.debug("Failed to resolve live hotkey badge for %s: %s", key, exc)
        return data

    if not fallback:
        return None

    # Dynamic fallback via CommandRegistry & HotkeyManager
    try:
        from atbcmder.core.cmd_registry import get_registry
        from atbcmder.core.hotkeys import HotkeyManager

        reg = get_registry()
        info = reg.get_info(canonical_key) or reg.get_info(key)
        if info:
            title_text = tr(info.description) if info.description else key  # i18n: dynamic
            desc_text = tr(info.description) if info.description else ""  # i18n: dynamic
            hk_mgr = HotkeyManager()
            ctx = info.hotkey_context if info else "Main"
            keys = hk_mgr.keys_for_command(canonical_key, ctx) or hk_mgr.keys_for_command(key, ctx)
            if not keys and ctx != "Main":
                keys = hk_mgr.keys_for_command(canonical_key, "Main") or hk_mgr.keys_for_command(key, "Main")
            if not keys and ctx != "FilePanel":
                keys = hk_mgr.keys_for_command(canonical_key, "FilePanel") or hk_mgr.keys_for_command(key, "FilePanel")
            sc_str = ""
            if keys:
                sc_str = format_badge_shortcut(keys[0])
            return TooltipData(
                title=title_text,
                description=desc_text,
                shortcut=sc_str,
                doc_url="https://cmder.aitobox.com/docs",
            )
    except Exception as exc:  # No tooltip for this key; Qt shows none.
        logger.debug("Failed to build fallback tooltip data for %s: %s", key, exc)

    return None
