"""
Data models and step definitions for the Newbie Interactive Tutorial.

Defines `TutorialStep` and `Chapter` dataclasses, and functions returning the
complete curriculum sequence:
- Mode A (observe): File mutations and modal viewers (safe observation).
- Mode B (interactive): Safe navigation, panel switching, tabs, and layout toggles.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from atbcmder.core.i18n import safe_tr, tr


@dataclass
class TutorialStep:
    """Definition of a single interactive or observation tutorial step."""

    id: str
    chapter: str
    title: str
    description: str
    target_name: str
    mode: str  # "observe" | "interactive"
    shortcut_hint: str | None = None
    expected_command: str | None = None
    placement: str = "auto"  # "top" | "bottom" | "left" | "right" | "center" | "auto"

    def __post_init__(self) -> None:
        valid_modes = ("observe", "interactive")
        if self.mode not in valid_modes:
            raise ValueError(f"Invalid mode {self.mode!r}, must be one of {valid_modes}")
        valid_placements = ("top", "bottom", "left", "right", "center", "auto")
        if self.placement not in valid_placements:
            raise ValueError(
                f"Invalid placement {self.placement!r}, must be one of {valid_placements}"
            )


@dataclass
class Chapter:
    """Curriculum chapter grouping related tutorial steps."""

    id: str
    title: str


def get_chapters() -> list[Chapter]:
    """Return the list of tutorial curriculum chapters."""
    return [
        Chapter("ch_dual_panel", tr("Dual-Panel Basics")),
        Chapter("ch_file_ops", tr("File Operations")),
        Chapter("ch_tabs", tr("Tab Management")),
        Chapter("ch_navigation", tr("Path Navigation")),
        Chapter("ch_views", tr("View Modes & Layout")),
        Chapter("ch_inspect", tr("File Inspection")),
        Chapter("ch_system_tools", tr("System Tools & Maintenance")),
        Chapter("ch_advanced", tr("Advanced Features & Help")),
        Chapter("ch_conclusion", tr("Completion & Next Steps")),
    ]


def get_tutorial_steps() -> list[TutorialStep]:
    """Return the ordered list of all onboarding tutorial steps."""
    is_mac = sys.platform == "darwin"
    is_linux = sys.platform.startswith("linux")

    steps = [
        # Chapter 1: Dual-Panel Basics
        TutorialStep(
            id="dual_panel_intro",
            chapter="ch_dual_panel",
            title=tr("Dual-Panel Overview"),
            description=tr(
                "ATBCmder displays two file panels side-by-side: Source (active) "
                "and Target (inactive). Most file operations naturally transfer items between them."
            ),
            target_name="left_panel",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="right",
        ),
        TutorialStep(
            id="dual_panel_switch",
            chapter="ch_dual_panel",
            title=tr("Switch Active Panel"),
            description=safe_tr(
                "Press %s or click the opposite panel to toggle active focus between "
                "the two panels (or use Commands → Swap Panels to swap them).",
                "Tab",
            ),
            target_name="right_panel",
            mode="interactive",
            shortcut_hint="Tab",
            expected_command="cm_SwitchPanel",
            placement="left",
        ),
        # Chapter 2: File Operations (Safe Observe Mode)
        TutorialStep(
            id="file_ops_mkdir",
            chapter="ch_file_ops",
            title=tr("Create New Folder"),
            description=safe_tr(
                "Select File → Create Directory from the menu bar, or press %s "
                "to create a new folder in the active directory (or Shift+F4 for a new text file).",
                "F7",
            ),
            target_name="fkey_F7",
            mode="observe",
            shortcut_hint="F7",
            expected_command=None,
            placement="top",
        ),
        TutorialStep(
            id="file_ops_copy",
            chapter="ch_file_ops",
            title=tr("Copy to Opposite Panel"),
            description=safe_tr(
                "Select File → Copy from the menu bar, or press %s to copy "
                "selected files or directories from the active panel directly into the destination panel.",
                "F5",
            ),
            target_name="fkey_F5",
            mode="observe",
            shortcut_hint="F5",
            expected_command=None,
            placement="top",
        ),
        TutorialStep(
            id="file_ops_move",
            chapter="ch_file_ops",
            title=tr("Move / Rename"),
            description=safe_tr(
                "Select File → Move from the menu bar, or press %s to move "
                "selected items to the opposite panel (or File → Rename / Shift+F6 to rename in-place).",
                "F6",
            ),
            target_name="fkey_F6",
            mode="observe",
            shortcut_hint="F6",
            expected_command=None,
            placement="top",
        ),
        TutorialStep(
            id="file_ops_delete",
            chapter="ch_file_ops",
            title=tr("Delete Files"),
            description=safe_tr(
                "Select File → Delete from the menu bar, or press %s to move "
                "selected files to the Trash (or Shift+F8 to permanently delete).",
                "F8",
            ),
            target_name="fkey_F8",
            mode="observe",
            shortcut_hint="F8",
            expected_command=None,
            placement="top",
        ),
        # Chapter 3: Tab Management (Interactive)
        TutorialStep(
            id="tab_new",
            chapter="ch_tabs",
            title=tr("Open a New Tab"),
            description=safe_tr(
                "Select Tabs → New Tab from the menu bar, press %s, "
                "or double-click the tab strip to open a new folder tab.",
                "⌘T" if is_mac else "Ctrl+T",
            ),
            target_name="active_panel.tab_bar",
            mode="interactive",
            shortcut_hint="⌘T" if is_mac else "Ctrl+T",
            expected_command="cm_NewTab",
            placement="bottom",
        ),
        TutorialStep(
            id="tab_switch",
            chapter="ch_tabs",
            title=tr("Switch Between Tabs"),
            description=safe_tr(
                "Select Tabs → Switch to Next Tab from the menu bar, press %s, "
                "or click any tab header to cycle through open folder tabs.",
                "⌃Tab" if is_mac else "Ctrl+Tab",
            ),
            target_name="active_panel.tab_bar",
            mode="interactive",
            shortcut_hint="⌃Tab" if is_mac else "Ctrl+Tab",
            expected_command="cm_NextTab",
            placement="bottom",
        ),
        TutorialStep(
            id="tab_close",
            chapter="ch_tabs",
            title=tr("Close Active Tab"),
            description=safe_tr(
                "Select Tabs → Close Tab from the menu bar, press %s, "
                "or middle-click a tab header to close the current tab. The last remaining tab cannot be closed.",
                "⌘W" if is_mac else "Ctrl+W",
            ),
            target_name="active_panel.tab_bar",
            mode="interactive",
            shortcut_hint="⌘W" if is_mac else "Ctrl+W",
            expected_command="cm_CloseTab",
            placement="bottom",
        ),
        TutorialStep(
            id="tab_lock",
            chapter="ch_tabs",
            title=tr("Lock & Protect Tabs"),
            description=safe_tr(
                "Select Tabs → Lock this tab from the menu bar, right-click any tab header, "
                "or press %s to lock or unlock a tab (marked with *). Navigating inside a locked tab "
                "automatically opens a new adjacent tab.",
                "⌘K" if is_mac else "Ctrl+K",
            ),
            target_name="active_panel.tab_bar",
            mode="interactive",
            shortcut_hint="⌘K" if is_mac else "Ctrl+K",
            expected_command="cm_ToggleLockTab",
            placement="bottom",
        ),
        TutorialStep(
            id="nav_hotlist",
            chapter="ch_tabs",
            title=tr("Directory Bookmarks (Hotlist)"),
            description=safe_tr(
                "Select Commands → Directory Hotlist from the menu bar, click the star icon above the panel, "
                "or press %s to quickly bookmark and jump to frequently used directories.",
                "⌘D" if is_mac else "Ctrl+D",
            ),
            target_name="active_panel.btn_hotlist",
            mode="interactive",
            shortcut_hint="⌘D" if is_mac else "Ctrl+D",
            expected_command="cm_DirHotList",
            placement="bottom",
        ),
        TutorialStep(
            id="tab_favorite",
            chapter="ch_tabs",
            title=tr("Favorite Tabs"),
            description=safe_tr(
                "Select Favorites → Save current tabs to a New Favorite Tabs from the menu bar, "
                "press %s, or right-click any tab to bookmark the current tab layout as a favorite group.",
                "⌘⇧D" if is_mac else "Ctrl+Shift+D",
            ),
            target_name="active_panel.btn_hotlist",
            mode="interactive",
            shortcut_hint="⌘⇧D" if is_mac else "Ctrl+Shift+D",
            expected_command="cm_SaveFavoriteTabs",
            placement="bottom",
        ),
        # Chapter 4: Path Navigation (Interactive)
        TutorialStep(
            id="nav_drive",
            chapter="ch_navigation",
            title=tr("Drive and Volume Selector"),
            description=safe_tr(
                "Click the drive selector button above the panel, or press %s "
                "(⌥F1 for Left, ⌥F2 for Right) to quickly switch between mounted disks, network shares, and root paths.",
                "⌥F1" if is_mac else "Alt+F1",
            ),
            target_name="active_panel.drive_combo",
            mode="interactive",
            shortcut_hint="⌥F1" if is_mac else "Alt+F1",
            expected_command="cm_LeftOpenDrives",
            placement="bottom",
        ),
        TutorialStep(
            id="nav_parent",
            chapter="ch_navigation",
            title=tr("Navigate to Parent Directory"),
            description=safe_tr(
                "Select Commands → Go to Parent Directory from the menu bar, press %s "
                "(or Backspace), or click the parent directory button [..] to move up one folder level.",
                "⌘↑" if is_mac else "Backspace",
            ),
            target_name="active_panel.breadcrumb_bar",
            mode="interactive",
            shortcut_hint="⌘↑" if is_mac else "Backspace",
            expected_command="cm_ChangeDirToParent",
            placement="bottom",
        ),
        TutorialStep(
            id="nav_edit_path",
            chapter="ch_navigation",
            title=tr("Enter Full Path and Go"),
            description=safe_tr(
                "Click the pencil icon next to the path bar, select Commands → Enter Full Path and Go, "
                "or press %s to paste or type a full directory or file path and press Enter to jump directly.",
                "⌘⇧G" if is_mac else "Ctrl+Shift+G",
            ),
            target_name="active_panel.btn_edit_path",
            mode="interactive",
            shortcut_hint="⌘⇧G" if is_mac else "Ctrl+Shift+G",
            expected_command="cm_EditPath",
            placement="bottom",
        ),
        TutorialStep(
            id="nav_history_prev",
            chapter="ch_navigation",
            title=tr("History Back Navigation"),
            description=safe_tr(
                "Select Commands → History Back from the menu bar, click the back arrow on the toolbar, "
                "or press %s to return to previously visited directories (macOS trackpad two-finger horizontal swipe is also supported in Options → File Views).",
                "⌘[" if is_mac else "Alt+Left",
            ),
            target_name="toolbar_history",
            mode="interactive",
            shortcut_hint="⌘[" if is_mac else "Alt+Left",
            expected_command="cm_ViewHistoryPrev",
            placement="bottom",
        ),
        TutorialStep(
            id="nav_history_list",
            chapter="ch_navigation",
            title=tr("Directory History List"),
            description=safe_tr(
                "Select Commands → Show Directory History from the menu bar, click the history icon on the breadcrumb bar, "
                "or press %s to view and jump directly to recent folders.",
                "⌥↓" if is_mac else "Alt+Down",
            ),
            target_name="active_panel.btn_history",
            mode="interactive",
            shortcut_hint="⌥↓" if is_mac else "Alt+Down",
            expected_command="cm_DirHistory",
            placement="bottom",
        ),
        TutorialStep(
            id="nav_quick_search",
            chapter="ch_navigation",
            title=tr("Quick Search & Filter"),
            description=safe_tr(
                "Type letters or Chinese Pinyin initials directly in the panel, select Commands → Quick Search, "
                "or press %s to locate matching files (or press ⌘F11 / Ctrl+F11 to filter by extension mask). Press Esc to dismiss.",
                "⌘S" if is_mac else "Ctrl+S",
            ),
            target_name="active_panel",
            mode="interactive",
            shortcut_hint="⌘S" if is_mac else "Ctrl+S",
            expected_command="cm_QuickSearch",
            placement="bottom",
        ),
        # Chapter 5: View Modes & Layout (Interactive)
        TutorialStep(
            id="view_thumbnails",
            chapter="ch_views",
            title=tr("Thumbnail View"),
            description=safe_tr(
                "Select Show → Thumbnails view from the menu bar, click the thumbnail icon on the toolbar, "
                "or press %s to preview pictures, videos, and documents.",
                "⌘⇧F1" if is_mac else "Ctrl+Shift+F1",
            ),
            target_name="menu_view",
            mode="interactive",
            shortcut_hint="⌘⇧F1" if is_mac else "Ctrl+Shift+F1",
            expected_command="cm_ThumbnailsView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_flat",
            chapter="ch_views",
            title=tr("Flat View (Branch View)"),
            description=safe_tr(
                "Select Show → Flat view from the menu bar, click the flat view button on the toolbar, "
                "or press %s to display all files in all subdirectories as a single unified list.",
                "⌘B" if is_mac else "Ctrl+B",
            ),
            target_name="menu_view",
            mode="interactive",
            shortcut_hint="⌘B" if is_mac else "Ctrl+B",
            expected_command="cm_FlatView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_columns",
            chapter="ch_views",
            title=tr("Detailed Columns View"),
            description=safe_tr(
                "Select Show → Full from the menu bar, click the list icon on the toolbar, "
                "or press %s for full file metadata including size, date, permissions, and attributes.",
                "⌘F2" if is_mac else "Ctrl+F2",
            ),
            target_name="menu_view",
            mode="interactive",
            shortcut_hint="⌘F2" if is_mac else "Ctrl+F2",
            expected_command="cm_ColumnsView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_tree",
            chapter="ch_views",
            title=tr("Directory Tree View"),
            description=safe_tr(
                "Select Show → Tree View (Replace) from the menu bar, or press %s "
                "to inspect and navigate nested directory hierarchies with ease in the active panel.",
                "⌘⇧F8" if is_mac else "Ctrl+Shift+F8",
            ),
            target_name="menu_view",
            mode="interactive",
            shortcut_hint="⌘⇧F8" if is_mac else "Ctrl+Shift+F8",
            expected_command="cm_TreeView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_layout",
            chapter="ch_views",
            title=tr("Horizontal / Vertical Layout"),
            description=tr(
                "Select Show → Horizontal Panels Mode from the menu bar, or click the layout toggle icon on the toolbar "
                "to switch between side-by-side and top-and-bottom dual-panel split layouts."
            ),
            target_name="menu_view",
            mode="interactive",
            shortcut_hint=None,
            expected_command="cm_HorizontalPanels",
            placement="bottom",
        ),

        # Chapter 6: File Inspection (Safe Observe Mode)
        TutorialStep(
            id="inspect_viewer",
            chapter="ch_inspect",
            title=tr("Universal File Viewer"),
            description=safe_tr(
                "Select File → View from the menu bar, or press %s to open the built-in Universal Viewer "
                "for previewing text, images, media, PDFs, markdown, sqlite, and raw hex.",
                "F3",
            ),
            target_name="fkey_F3",
            mode="observe",
            shortcut_hint="F3",
            expected_command=None,
            placement="top",
        ),
        TutorialStep(
            id="inspect_editor",
            chapter="ch_inspect",
            title=tr("Internal Text Editor"),
            description=safe_tr(
                "Select File → Edit from the menu bar, or press %s to open the integrated code and text editor "
                "with syntax highlighting, line numbers, and search.",
                "F4",
            ),
            target_name="fkey_F4",
            mode="observe",
            shortcut_hint="F4",
            expected_command=None,
            placement="top",
        ),
        # Chapter 7: System Tools & Maintenance (Safe Observe Mode)
        TutorialStep(
            id="system_status",
            chapter="ch_system_tools",
            title=tr("System Status & Live Monitor"),
            description=safe_tr(
                "Monitor real-time CPU, RAM, and network status in the toolbar capsule. "
                "Click the capsule or select Tools → System Status... (or press %s) for detailed diagnostics.",
                "⌘⇧M" if is_mac else "Ctrl+Shift+M",
            ),
            target_name="status_bar_widget",
            mode="observe",
            shortcut_hint="⌘⇧M" if is_mac else "Ctrl+Shift+M",
            expected_command=None,
            placement="bottom",
        ),
        TutorialStep(
            id="disk_analyzer",
            chapter="ch_system_tools",
            title=tr("Disk Usage Analyzer"),
            description=tr(
                "Analyze storage distribution with interactive folder treemaps and sunburst views. "
                "Find large files and space hogs quickly via Tools → Disk Usage Analyzer..."
            ),
            target_name="menu_tools",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="bottom",
        ),
        TutorialStep(
            id="recent_changes",
            chapter="ch_system_tools",
            title=tr("Recently Modified Files"),
            description=tr(
                "Quickly track down recently created or modified files and folders across your disk "
                "by time range (1 hour to 30 days) and file size via Tools → View Recently Modified Files/Folders..."
            ),
            target_name="menu_tools",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="bottom",
        ),
        TutorialStep(
            id="system_cleaner",
            chapter="ch_system_tools",
            title=tr("System Cleaner"),
            description=tr(
                "Safely scan and clean system caches, user logs, Xcode derived data, and trash. "
                "Inspect items before deletion via Tools → Clean System..."
            ),
            target_name="menu_tools",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="bottom",
        ),
        TutorialStep(
            id="app_uninstaller",
            chapter="ch_system_tools",
            title=tr("Application Uninstaller"),
            description=tr(
                "Completely remove applications along with their hidden configuration files, "
                "preferences, and remnant caches via Tools → Uninstall App..."
            ),
            target_name="menu_tools",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="bottom",
        ),
        # Chapter 8: Advanced Capabilities
        TutorialStep(
            id="advanced_portal",
            chapter="ch_advanced",
            title=tr("Advanced Capabilities"),
            description=(
                tr(
                    "Explore more features: File Archiving (File → Pack Files...), "
                    "Full-Text Search (Commands → Search... or ⌥F7), Folder Sync (Commands → Synchronize dirs...), "
                    "Remote & Cloud Drives (Network → Manage Connections... for FTP/SFTP/SMB/WebDAV/Google Drive/Dropbox), "
                    "and Custom Columns & Finder Color Tags (Configuration → Preferences...). "
                    'Visit <a href="https://cmder.aitobox.com">cmder.aitobox.com</a> for guides.'
                )
                if is_mac
                else tr(
                    "Explore more features: File Archiving (File → Pack Files...), "
                    "Full-Text Search (Commands → Search... or Alt+F7), Folder Sync (Commands → Synchronize dirs...), "
                    "Remote & Cloud Drives (Network → Manage Connections... for FTP/SFTP/WebDAV/Google Drive/Dropbox), "
                    "and Custom Columns (Configuration → Preferences...). "
                    'Visit <a href="https://cmder.aitobox.com">cmder.aitobox.com</a> for guides.'
                )
                if is_linux
                else tr(
                    "Explore more features: File Archiving (File → Pack Files...), "
                    "Full-Text Search (Commands → Search... or Alt+F7), Folder Sync (Commands → Synchronize dirs...), "
                    "Remote & Cloud Drives (Network → Manage Connections... for FTP/SFTP/SMB/WebDAV/Google Drive/Dropbox), "
                    "and Custom Columns & Finder Color Tags (Configuration → Preferences...). "
                    'Visit <a href="https://cmder.aitobox.com">cmder.aitobox.com</a> for guides.'
                )
            ),
            target_name="window_center",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="center",
        ),
        # Chapter 9: Conclusion & Recap
        TutorialStep(
            id="tutorial_finish",
            chapter="ch_conclusion",
            title=tr("Congratulations!"),
            description=tr(
                "You have completed the ATBCmder onboarding tutorial. You can reopen "
                "this guide anytime from the Help menu: Help → Interactive Tutorial..."
            ),
            target_name="window_center",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="center",
        ),
    ]
    return [step for step in steps if _step_available(step.id)]


# Steps that tour macOS-only tools; they are skipped where the tool is absent.
_STEP_FEATURES: dict[str, str] = {
    "system_cleaner": "system_clean",
    "app_uninstaller": "app_uninstall",
}


def _step_available(step_id: str) -> bool:
    feature = _STEP_FEATURES.get(step_id)
    if feature is None:
        return True
    from atbcmder.platform.capabilities import feature_available

    return feature_available(feature, platform_name=sys.platform)
