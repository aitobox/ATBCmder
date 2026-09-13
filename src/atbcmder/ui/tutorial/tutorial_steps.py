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

from atbcmder.core.i18n import tr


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
        Chapter("ch_advanced", tr("Advanced Features & Help")),
        Chapter("ch_conclusion", tr("Completion & Next Steps")),
    ]


def get_tutorial_steps() -> list[TutorialStep]:
    """Return the ordered list of all onboarding tutorial steps."""
    is_mac = sys.platform == "darwin"

    return [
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
            description=tr(
                "Press Tab or click the right panel to toggle active focus between "
                "the two panels. Notice how the active header highlight updates."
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
            description=tr(
                "Press F7 to create a new folder in the active directory, "
                "or Shift+F4 to create a new empty text file."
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
            description=tr(
                "Press F5 to copy selected files or directories from the active "
                "panel directly into the destination panel."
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
            description=tr(
                "Press F6 to move selected items to the opposite panel, "
                "or rename them in-place with Shift+F6."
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
            description=tr(
                "Press F8 or Delete to move selected files to the system Trash, "
                "or Shift+F8 to permanently delete."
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
            description=tr(
                "Each panel supports multi-tab browsing. Press Ctrl+T (or ⌘T on macOS) "
                "or double-click the tab strip to open a new tab."
            ),
            target_name="active_panel.tab_widget",
            mode="interactive",
            shortcut_hint="⌘T" if is_mac else "Ctrl+T",
            expected_command="cm_NewTab",
            placement="bottom",
        ),
        TutorialStep(
            id="tab_switch",
            chapter="ch_tabs",
            title=tr("Switch Between Tabs"),
            description=tr(
                "Press Ctrl+Tab or click a tab header to quickly cycle through open folder tabs."
            ),
            target_name="active_panel.tab_widget",
            mode="interactive",
            shortcut_hint="Ctrl+Tab",
            expected_command="cm_NextTab",
            placement="bottom",
        ),
        TutorialStep(
            id="tab_close",
            chapter="ch_tabs",
            title=tr("Close Active Tab"),
            description=tr(
                "Press Ctrl+W (or ⌘W on macOS) to close the current tab. "
                "The last remaining tab cannot be closed."
            ),
            target_name="active_panel.tab_widget",
            mode="interactive",
            shortcut_hint="⌘W" if is_mac else "Ctrl+W",
            expected_command="cm_CloseTab",
            placement="bottom",
        ),
        TutorialStep(
            id="tab_favorite",
            chapter="ch_tabs",
            title=tr("Favorite Tabs"),
            description=tr(
                "Use Tabs → Save Favorite Tabs to bookmark the current tab layout as a favorite "
                "for quick recall later."
            ),
            target_name="active_panel.tab_widget",
            mode="interactive",
            shortcut_hint=None,
            expected_command="cm_SaveFavoriteTabs",
            placement="bottom",
        ),
        # Chapter 4: Path Navigation (Interactive)
        TutorialStep(
            id="nav_drive",
            chapter="ch_navigation",
            title=tr("Drive and Volume Selector"),
            description=tr(
                "Use the drive selector button or press Alt+F1/Alt+F2 to quickly switch "
                "between mounted disks, network shares, and root paths."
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
            description=tr(
                "Press Backspace (or ⌘↑ on macOS) or click the parent directory button [..] "
                "to move up one folder level."
            ),
            target_name="active_panel.breadcrumb_bar",
            mode="interactive",
            shortcut_hint="⌫ / ⌘↑" if is_mac else "Backspace",
            expected_command="cm_ChangeDirToParent",
            placement="bottom",
        ),
        TutorialStep(
            id="nav_history_prev",
            chapter="ch_navigation",
            title=tr("History Back Navigation"),
            description=tr(
                "Press Alt+Left (or ⌘[ on macOS) to go back to previously visited "
                "directories in your browsing history."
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
            description=tr(
                "Press Alt+Down (or Ctrl+H) or click the history icon to view "
                "and jump directly to recent folders."
            ),
            target_name="active_panel.breadcrumb_bar",
            mode="interactive",
            shortcut_hint="⌥↓" if is_mac else "Alt+Down",
            expected_command="cm_DirHistory",
            placement="bottom",
        ),
        # Chapter 5: View Modes & Layout (Interactive)
        TutorialStep(
            id="view_thumbnails",
            chapter="ch_views",
            title=tr("Thumbnail View"),
            description=tr(
                "Switch to Thumbnail View (Ctrl+Shift+F1) for viewing picture, "
                "video, and document previews. Use the View menu or toolbar."
            ),
            target_name="main_toolbar",
            mode="interactive",
            shortcut_hint="⌃⇧F1" if is_mac else "Ctrl+Shift+F1",
            expected_command="cm_ThumbnailsView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_flat",
            chapter="ch_views",
            title=tr("Flat View (Branch View)"),
            description=tr(
                "Switch to Flat View (Ctrl+B) to display all files in all "
                "subdirectories as a single unified list."
            ),
            target_name="main_toolbar",
            mode="interactive",
            shortcut_hint="⌃B" if is_mac else "Ctrl+B",
            expected_command="cm_FlatView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_columns",
            chapter="ch_views",
            title=tr("Detailed Columns View"),
            description=tr(
                "Switch to Detailed Columns View (Ctrl+F2) for full file metadata "
                "including size, date, permissions, and attributes."
            ),
            target_name="main_toolbar",
            mode="interactive",
            shortcut_hint="⌃F2" if is_mac else "Ctrl+F2",
            expected_command="cm_ColumnsView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_tree",
            chapter="ch_views",
            title=tr("Directory Tree View"),
            description=tr(
                "Toggle the Directory Tree panel (View → Tree View) to inspect and navigate nested "
                "directory hierarchies with ease."
            ),
            target_name="menu_view",
            mode="interactive",
            shortcut_hint="⌃⇧F8" if is_mac else "Ctrl+Shift+F8",
            expected_command="cm_TreeView",
            placement="bottom",
        ),
        TutorialStep(
            id="view_layout",
            chapter="ch_views",
            title=tr("Horizontal / Vertical Layout"),
            description=tr(
                "Toggle between vertical (side-by-side) and horizontal "
                "(top-and-bottom) dual-panel split layouts via View → Horizontal Panels."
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
            description=tr(
                "Press F3 to open the built-in Universal Viewer. It previews text, "
                "images, media, PDFs, markdown, sqlite, and raw hex."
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
            description=tr(
                "Press F4 to open the integrated code and text editor with syntax "
                "highlighting, line numbers, and search."
            ),
            target_name="fkey_F4",
            mode="observe",
            shortcut_hint="F4",
            expected_command=None,
            placement="top",
        ),
        # Chapter 7: Advanced Capabilities
        TutorialStep(
            id="advanced_portal",
            chapter="ch_advanced",
            title=tr("Advanced Capabilities"),
            description=tr(
                "Explore more features: Archive compression/decompression, "
                "full-text Search (Alt+F7), Folder Sync, Semantic AI Search, "
                "and remote network connections (FTP/SFTP/Samba/WebDAV). "
                'Visit <a href="https://cmder.aitobox.com">cmder.aitobox.com</a> for guides.'
            ),
            target_name="window_center",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="center",
        ),
        # Chapter 8: Conclusion & Recap
        TutorialStep(
            id="tutorial_finish",
            chapter="ch_conclusion",
            title=tr("Congratulations!"),
            description=tr(
                "You have completed the ATBCmder onboarding tutorial. You can reopen "
                "this guide anytime from the Help menu: Help -> Interactive Tutorial..."
            ),
            target_name="window_center",
            mode="observe",
            shortcut_hint=None,
            expected_command=None,
            placement="center",
        ),
    ]
