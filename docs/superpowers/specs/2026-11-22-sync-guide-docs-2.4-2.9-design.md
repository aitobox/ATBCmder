# Design: Sync Major Feature Updates (v2.4.0 – v2.9.0) to English User Guide

**Date:** 2026-11-22  
**Status:** Ready for User Review (Builder Check Completed)

---

## 1. Intent & Why

Between versions 2.4.0 and 2.9.0, ATBCmder shipped major high-frequency features and UX refinements across path navigation, tab locking, trackpad gestures, background system tray residency and permission-free global hotkeys, customizable panel columns, Finder color tags, integrated system tools (`Recent Changes`, per-application `System Cleaner` with real kept sizes/reasons, sandbox `Top Processes` + `Running Applications`), network VFS password prompts and column sorting, sandbox terminal handoff, and the 32-step interactive tutorial.

While release notes in `docs/guide/en/download.md` are up to date through 2.9.0, the primary thematic guide chapters in `docs/guide/en/` are missing these capabilities or still document outdated shortcut/behavior assumptions. Synchronizing all chapters ensures users exploring any topic—from navigation and preferences to system maintenance, keyboard shortcuts, and practical recipes—find accurate, cohesive, up-to-date documentation.

---

## 2. Goals, Non-Goals, Anti-Goals & Constraints

### Goals
- Integrate all 10 verified feature areas (v2.4.0 – v2.9.0) directly into the 10 thematic guide documents under `docs/guide/en/`:
  - `navigation_and_tabs.md`
  - `preferences_and_customization.md`
  - `system_tools.md`
  - `file_operations.md`
  - `power_tools.md`
  - `network_and_vfs.md`
  - `getting_started.md`
  - `index.md`
  - `keyboard_shortcuts.md`
  - `faq_howtos.md`
- Update explanatory prose, ASCII diagrams, configuration tables, dual-matrix shortcut tables, and step-by-step FAQ recipes so every chapter reads as a single, consistent guide for the current application.
- Correct stale shortcut entries discovered during codebase verification (e.g., `Shift+F2` is `cm_FocusCmdLine` while `cm_EditPath` is `⌘⇧G`; `⌘K` is `cm_ToggleLockTab` rather than `cm_CalculateChecksum`; `cm_DiskUsageAnalyzer` no longer hardcodes `⌘⇧D` so `cm_SaveFavoriteTabs` uses `⌘⇧D` cleanly).

### Non-Goals
- Do not modify `docs/guide/en/download.md` (already contains release notes through 2.9.0) or `docs/guide/en/privacy_policy.md`.
- Do not create standalone "What's New" supplement files or fragment guides by version.
- Do not capture or regenerate binary PNG screenshots unless explicitly requested separately.

### Anti-Goals
- **Strictly NO version callout badges or inline version tags** (e.g., `> [!NOTE] Available since v2.8.0` or `(v2.9.0+)`), per explicit user requirement.
- Do not invent command IDs, configuration keys, menu titles, or shortcuts — every symbol (`cm_*`, config section/key, UI label, shortcut) must match the verified `src/atbcmder/` codebase verbatim.

### Constraints
- Preserve existing markdown style, GitHub-flavored alerts (`> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, `> [!CAUTION]`), ASCII diagram box drawing style, Dual-Matrix shortcut tables (`macOS Shortcut` | `Classic Commander Key` | `Command ID`), and cross-chapter relative links.
- Target files exclusively under `docs/guide/en/`.

---

## 3. Approaches Considered

### Approach A: Deep Thematic Integration Across Existing Chapters (Selected)
- **Description**: Weave all 10 feature domains directly into the relevant chapters, ASCII diagrams, preference tables, master keyboard reference tables, and step-by-step FAQ recipes.
- **Trade-offs**: Touches 10 Markdown files, requiring careful consistency across chapters and shortcut tables; yields a seamless, unified manual where users discover every feature in its natural context.

### Approach B: Append Addendum Sections at the End of Each Chapter (Rejected)
- **Description**: Leave existing sections untouched and append "Additional Updates" subsections at the bottom of affected chapters.
- **Why Rejected**: Leaves primary ASCII diagrams, Dual-Matrix cheat sheets, and shortcut tables inconsistent or outdated, creating conflicting instructions inside the same file.

**Chosen: Approach A.**

---

## 4. Decided Design Details (Chapter-by-Chapter Mapping)

### 4.1 `docs/guide/en/navigation_and_tabs.md`
1. **Path Bar "Enter Full Path and Go" (`btn_edit_path` / `cm_EditPath` / `⌘⇧G` / `Ctrl+Shift+G`)**:
   - Update the Section 1 Dual-Matrix Cheat Sheet, Section 2 ("Finder-Style Interactive Breadcrumb Bar"), and Section 11 Reference Table.
   - Replace the stale `Shift+F2` mention in Section 2 item 4 with the verified triggers:
     1. Click the pencil icon button (`btn_edit_path`) positioned immediately to the left of the Parent Directory (`btn_up`) button.
     2. Double-click the blank space to the right of the breadcrumb chain.
     3. Press **`Cmd+Shift+G`** (`⌘⇧G` / `Ctrl+Shift+G`), or choose **Commands ➔ Enter Full Path and Go** (`cm_EditPath`).
   - Document full path submission semantics:
     - Automatically pre-fills and highlights the current path for instant `⌘V` replacement.
     - Normalizes pasted text: trims surrounding whitespace, strips matching outer quotes (`"..."` / `'...'`), expands `~`, `$VAR`, and `%VAR%`, resolves relative local paths against the current directory, and preserves `vfs://` URIs verbatim.
     - **File-path targeting**: Entering an existing local file path automatically navigates to its parent directory and highlights/focuses that file in the panel.
     - **Error retention**: If the path does not exist or fails to load, the inline editor stays open with a red error border and a non-blocking status bar message so the user can edit and retry without re-pasting (`Esc`, clicking outside, or clicking `btn_edit_path` again cancels and restores breadcrumbs).
2. **Tab Locking Toggle (`cm_ToggleLockTab` / `⌘K` / `Ctrl+K`) & Context Menu Shortcuts**:
   - Update Section 3 ("Tab Operations & Hotkeys" and "Tab Locking Modes") and Section 11 Reference Table.
   - Document **`Cmd+K`** (`⌘K` / `Ctrl+K` / `cm_ToggleLockTab`) to toggle locking on the active tab (`normal` ↔ `locked`).
   - Document top menu bar **Tabs ➔ Lock this tab / Unlock tab** and **Locked, but directory changes allowed** (`cm_SetTabOptionLockWithSubdirs`), plus `cm_SetTabOptionLockNoNavigation` in Hotkeys configuration.
   - Document that the macOS tab bar right-click context menu displays right-aligned shortcuts (`⌘T`, `⌘W`, `⌘K`, `⇧⌘D`, etc.) synchronized with `HotkeyManager`, dynamically showing `⌘K` on whichever lock/unlock action executes next.
   - Also align Section 4 ("Favorite Tabs Commands") and Section 11 with `cm_SaveFavoriteTabs` shortcut `Cmd+Shift+D` (`⌘⇧D` / `Ctrl+Shift+D`).
3. **Trackpad Two-Finger Horizontal Swipe Tuning**:
   - Update Section 6 ("MacBook Trackpad Horizontal Swipe Navigation") to document broad hardware compatibility across built-in MacBook trackpads and Apple Magic Trackpads, tuned swipe sensitivity, horizontal dominance filtering, momentum drift suppression, automatic panel hover focus, and equivalence to `Option+Left` / `Option+Right` (`view.trackpad_swipe_navigation` in **Preferences ➔ File Views**).
4. **Customizable Panel Columns & macOS Finder Color Tags in Full Columns View**:
   - Update Section 7.1 ("Full Columns View") to explain that secondary columns (`Ext`, `Size`, `Modified`, `Permissions`, `Owner`) can be toggled visible/hidden and drag-reordered globally in **Preferences ➔ File Views ➔ Columns** (`view.panel_column_order`, `view.panel_column_visible`), while `Name` stays pinned first.
   - Document the optional macOS **Finder Color Tag** column (`view.show_color_tags`), displaying crisp color dots with localized tooltips for all 7 canonical Finder colors (`Red`, `Orange`, `Yellow`, `Green`, `Blue`, `Purple`, `Gray`) across all 31 UI languages alongside custom user tags.

### 4.2 `docs/guide/en/preferences_and_customization.md`
1. **System Tray Residency & Carbon Permission-Free Global Hotkey (`⌘⌥H` / `Ctrl+Alt+H`)**:
   - Update Section 2.2 (`General`) and expand Section 3.5 ("Global Show/Hide Window Hotkey") into a clear workflow guide for high-frequency background usage:
     - Enable **Minimize to system tray** (`ui.minimize_to_tray`, requires restart) in **Preferences ➔ General** so minimizing or hiding keeps ATBCmder resident in the macOS menu bar system tray (`Show Main Window`, `Options`, `Exit`) instead of cluttering the Dock/Cmd+Tab switcher.
     - Press the global **Show/Hide Window Hotkey** (`ui.global_hotkey`, default `Ctrl+Alt+H` / `⌘⌥H` on macOS, takes effect immediately without restart) from anywhere in macOS—even inside other full-screen apps—to toggle ATBCmder immediately to the front (restoring exact window geometry) or back to the tray.
     - Highlight that macOS global hotkeys use native Carbon `RegisterEventHotKey` APIs—working **out of the box without requiring Accessibility permissions** in macOS System Settings—and use `_MacAwareKeySequenceEdit` Option-key (`⌥`) normalization so Option combinations capture cleanly without dead-key/accent conflicts.
2. **Customizable Column Visibility & Ordering + Finder Color Tags (`page_fileview.py`)**:
   - Update Section 1, Section 2.2 (`File Views`), and Section 4 ASCII diagram and subsections:
     - **Columns Configuration (`view.panel_column_order`, `view.panel_column_visible`)**: Under **Preferences ➔ File Views ➔ Columns**, check/uncheck `Ext`, `Size`, `Modified`, `Permissions`, and `Owner`, drag the `⠿` handle to change global display order across both panels (`Name` always remains first), or click **Reset to Defaults**. Changes take effect immediately on Apply/OK (and Brief View continues to show Name-only cleanly).
     - **Color Tags (macOS) (`view.show_color_tags`, `view.color_tag_sync_interval_ms`)**: Check **Show macOS Finder color tags in file panel** and set **Live-sync interval** (`0` = Disabled up to `300 s`, default `30.0 s`) to display Finder color tag dots with 31-language localized tooltips.

### 4.3 `docs/guide/en/system_tools.md`
1. **Expand from 4 to 5 Integrated System Tools — Add `Recent Changes` (`cm_RecentChanges`)**:
   - Update Chapter intro, Section 1 Visual Quickstart ASCII diagram & Shortcut Matrix, and Section 8 Master Reference Table to include **Recent Changes** (**Tools ➔ View Recently Modified Files/Folders...**, command `cm_RecentChanges`).
   - Add a dedicated section detailing **Recent Changes (`cm_RecentChanges`)**:
     - Searches recently created or modified files and folders sorted by disk usage (`Size on disk`).
     - Flexible scope & filters: configurable root path (with **Browse...**), `Files` / `Folders` checkboxes, time range presets (**Last hour**, **Last day**, **Last week**, or **Custom time range** with start/end timestamps), and **Ignore files smaller than** minimum size filter (`1 KB`, `1 MB`, `10 MB`, or **Custom size** in `B`/`KB`/`MB`/`GB`).
     - Fast discovery seeded by macOS Spotlight metadata while computing recursive folder sizes (marking lower-bound estimates with `≥` when incomplete); real-time case-insensitive name/path filter box; direct actions to **Reveal in Finder** (or double-click), **Open in ATBCmder Panel**, or **Move to Trash**.
2. **System Status & Diagnostics (`cm_SystemStatus` / `⌘⇧M`) Sandbox Dual-Mode & Top Processes**:
   - Update Section 2 (`StatusPopup`) and Section 3 (`SystemStatusPanel`):
     - Explain native Darwin process collection (`sysctl KERN_PROC_UID` + `proc_pidinfo`) that populates **Top Processes** (union of top CPU % and top RSS memory processes) out of the box inside the Mac App Store sandbox with the `Current user processes` / `Current user processes (App Sandbox)` indicator.
     - Document the **Dual-Tab Bottom Section in Sandboxed Mode** in `SystemStatusPanel`: switches between **Top Processes** (covering current-user CLI, developer, helper, and GUI processes) and **Running Applications** (instant cached icon rendering for regular & menu-bar accessory apps, filtering out background widget/XPC noise), plus sandbox-compliant context menu actions on process rows (**Quit**, **Force Quit**, **Bring to Front**, **Reveal in Finder** for GUI apps, and **View in Activity Monitor…**).
3. **System Cleaner (`cm_CleanSystem` / `⌘⇧C`) Per-Application Tree View, Real Kept Sizes & Transparent Reasons**:
   - Update Section 5 to replace the outdated flat-categories-only description with the current implementation:
     - **Dual Grouping Tree View**: Switch between **Group by category** and **Group by application** alongside a real-time search box to inspect and selectively clean individual apps, profiles, caches, and logs.
     - **Real Kept Sizes & Tiered Size Sorting**: Kept items (greyed out and non-checkable) display their measured disk footprint (or `≥ X` lower-bound prefix when hitting traversal limits or unreadable subpaths) instead of `Unknown`. Mixed groups show only cleanable bytes in `Size` (matching `Total Reclaimable`) and append `+<size> kept` in `Status`, while size sorting ranks reclaimable groups above kept-only groups.
     - **Precise Retention Reasons & Scan Transparency**: Document localized retention codes (`Application is running`, `Application state is unknown`, `Contains database`, `In use by a process`, `Cannot verify if in use`, `Contains symbolic link`, `Too many files`, `No write permission`, `Excluded by whitelist`, `Protected data`), bottom scan completeness summaries (`%1 item(s) could not be fully verified`), and **Reveal in Finder** / **Open in ATBCmder Panel** navigation actions.

### 4.4 `docs/guide/en/file_operations.md`
1. **Clipboard Collision-Safe Auto-Rename (`cm_PasteFromClipboard`)**:
   - In Section 2.1 ("Standard macOS Clipboard"), document that pasting (`Cmd+V`) files or folders whose names already exist in the destination safely auto-renames the pasted items using incremental numeric suffixes (e.g., `name (1).ext`, `name (2).ext`) rather than overwriting existing data.
2. **Shift+Click Batch Deselection**:
   - In Section 4.3 ("Range and Point Selection"), document that holding `Shift+Click` on an already-selected item batch-deselects the contiguous range back to the anchor row without disturbing unrelated selections outside that range.

### 4.5 `docs/guide/en/power_tools.md`
1. **Search Dialog Default Focus & Enter Debounce**:
   - In Section 5.1 ("Launching Search"), document that opening the Search dialog (`Cmd+F` / `Alt+F7`) focuses and highlights the file pattern input immediately for zero-click typing, and safely guards against accidental search cancellation from `Enter` key double-triggering.
2. **Mac App Store Sandboxed Terminal Handoff**:
   - In Section 7.5 ("Embedded System Terminal"), document both execution modes when running shell commands from the bottom command bar (`MainWindow.cmd_edit`) or terminal actions:
     - Standard builds open your configured terminal (`Terminal.app`, `iTerm2`, etc.) in the active panel directory with the command pre-filled.
     - Mac App Store sandboxed builds open the terminal directly at the active panel's working directory, automatically copy the exact command to the system clipboard, and prompt in the status bar: *"Terminal opened and command copied. Press ⌘V, then Return to run it."*

### 4.6 `docs/guide/en/network_and_vfs.md`
1. **On-Demand Network Authentication (`NetworkPasswordDialog`) & Session Credential Caching (`VFSSessionCache`)**:
   - In Section 7 & Section 8, document that navigating to an unremembered SFTP, FTP/FTPS, SMB, or WebDAV connection opens `NetworkPasswordDialog` (with username adjustment, password reveal/mask toggle, and optional **Remember password (stored in system keychain)** checkbox), cleanly rolling back navigation if canceled. Unsaved credentials persist in `VFSSessionCache` for the current session and survive editing connection profiles in Connection Manager.
2. **Network VFS Column Sorting & Header Sync**:
   - In Section 2.2 ("Seamless Dual-Panel Integration"), document that remote network VFS panels (`VfsTableModel`) support sorting across `Name`, `Ext`, `Size`, `Date Modified`, and `Attributes` by clicking column headers or using sort hotkeys (`⌃F3`–`⌃F6`), keeping directories pinned to the top and keeping header sort arrows synchronized bidirectionally with the **Sort** menu.

### 4.7 `docs/guide/en/getting_started.md` & `docs/guide/en/index.md`
1. **Interactive Onboarding Tutorial (`cm_Tutorial`)**:
   - In `getting_started.md` (Section 1 / Section 2) and `index.md` ("Track A: New to Dual-Panel File Managers?"), highlight the 32-step **Interactive Tutorial** (**Help ➔ Interactive Tutorial...**, `cm_Tutorial`) with live UI spotlighting and hands-on practice for dual panels, tab locking (`⌘K`), path editing (`⌘⇧G`), quick search, view modes, and system tools.
2. **Interface Landmarks & Overview Parity**:
   - Update `[3] Breadcrumb Bar` in `getting_started.md` and `index.md` to document the pencil **Enter Full Path and Go** button (`btn_edit_path` / `⌘⇧G`).
   - Update `[4] Folder Tabs` to mention `⌘K` tab locking toggle and visible context menu shortcuts.
   - Update `[5] Dual File Panels` to mention customizable columns and Finder color tags.
   - Mention background system tray residency & `⌘⌥H` global hotkey in `getting_started.md` and `index.md` (Chapter 8 summary).
   - Update Chapter 7 summary in `index.md` to list all 5 integrated system tools, adding **Recent Changes** (`cm_RecentChanges`) and per-application **System Cleaner**.

### 4.8 `docs/guide/en/keyboard_shortcuts.md`
1. **Section 4.3 (`Panel Navigation & Bookmarks`)**:
   - Add `cm_EditPath` — **Enter full path and go** (`⇧⌘G` / `Ctrl+Shift+G`, Context: `Main`).
   - Update `cm_ConfigDirHotList` — **Open Directory Hotlist configuration dialog** (`⌥⌘D` / `Ctrl+Alt+D`, Context: `Main`, matching `CommandRegistry` in `panel_commands.py` so `⇧⌘D` / `Ctrl+Shift+D` is cleanly reserved for `cm_SaveFavoriteTabs`; align matching rows in `navigation_and_tabs.md` and `preferences_and_customization.md`).
2. **Section 4.5 (`Tabs & Window Management`)**:
   - Add `cm_ToggleLockTab` — **Lock / unlock active folder tab** (`⌘K` / `Ctrl+K`, Context: `Main`).
   - Add `cm_SaveFavoriteTabs` — **Save current tabs to a New Favorite Tabs** (`⇧⌘D` / `Ctrl+Shift+D`, Context: `Main`).
   - Update tab lock descriptions (`cm_SetTabOptionLock`, `cm_SetTabOptionLockWithSubdirs`, `cm_SetTabOptionNormal`) to note macOS context menu shortcut visibility and dynamic `⌘K` hints.
3. **Section 4.6 (`Power Tools & Utilities`)**:
   - Remove erroneous `/ ⌘K` from `cm_CalculateChecksum` (keep `⌃X` / `Ctrl+X`), ensuring `⌘K` belongs exclusively to `cm_ToggleLockTab` as in the codebase.
4. **Section 4.7 (`Integrated System Tools`)**:
   - Add `cm_RecentChanges` — **Open Recent File & Folder Changes Tool** (`*(Menu: Tools ➔ View Recently Modified Files/Folders...)*`, Context: `Main`).
   - Remove the stale `⌘⇧D` / `Ctrl+Shift+D` shortcut from `cm_DiskUsageAnalyzer` (replace with `*(Menu: Tools ➔ Disk Usage Analyzer...)*`, matching `main_window_menus.py` and `window_commands.py` after commit `33243e4c`, and align `system_tools.md` accordingly).
5. **Section 4.8 (`System, Configuration & Help`)**:
   - Add `cm_Tutorial` — **Launch Interactive Onboarding Tutorial** (`*(Menu: Help ➔ Interactive Tutorial...)*`, Context: `Main`).
   - Add **Global Show/Hide Window Hotkey** (`⌘⌥H` / `Ctrl+Alt+H`, configured in **Preferences ➔ General** when tray residency is enabled).

### 4.9 `docs/guide/en/faq_howtos.md`
1. **Update Section 2.6 ("Recipe 6: Protecting Workspaces with Total Commander-Style Tab Locking")**:
   - Add **`Cmd+K`** (`⌘K` / `Ctrl+K` / `cm_ToggleLockTab`) for instant locking/unlocking and note that tab context menu items display their bound keyboard shortcuts on macOS.
2. **Add Section 2.9 ("Recipe 9: Instant Path Editing & Direct File Jumping with 'Enter Full Path and Go' (`⌘⇧G`)")**:
   - Walk through triggering edit mode via the pencil icon (`btn_edit_path`), double-clicking the breadcrumb bar, or pressing `Cmd+Shift+G` (`⌘⇧G`), pasting quoted paths from Terminal/Finder, jumping straight to a file's parent folder with the cursor focused on that file, and correcting typos with red-border input retention.
3. **Add Section 2.10 ("Recipe 10: Staying Resident in the Background with System Tray & Global Hotkey (`⌘⌥H`)")**:
   - Walk through enabling **Minimize to system tray** in **Preferences ➔ General** (and restarting once), customizing the **Show/Hide Window Hotkey** (`Cmd+Option+H` / `⌘⌥H` using permission-free Carbon `RegisterEventHotKey` with zero Accessibility prompt required), and toggling ATBCmder instantaneously from any app or full-screen space.
4. **Add Section 2.11 ("Recipe 11: Customizing File Panel Columns & Viewing macOS Finder Color Tags")**:
   - Walk through opening **Preferences ➔ File Views**, toggling visibility and drag-reordering columns (`Ext`, `Size`, `Modified`, `Permissions`, `Owner`), and enabling macOS **Finder Color Tags** with localized tooltips and configurable live-sync interval.

---

## 5. What's Left to the Builder

- Exact prose wording, Markdown table formatting/alignment, and ASCII box proportions matching the surrounding sections in each `docs/guide/en/*.md` file.
- Auditing every `docs/guide/en/*.md` cross-link, anchor link, and image link after editing, and verifying that zero version callout badges (`Available since v2.x`) exist anywhere in `docs/guide/en/`.
- Updating section numbering where new sections or recipes are inserted (e.g., `system_tools.md` Sections 4–8 and `faq_howtos.md` Recipes 9–11) and keeping internal anchor links in sync.
