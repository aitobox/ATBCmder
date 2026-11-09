# Sync Major Feature Updates (v2.5.0 - v2.7.0) to Guide Documentation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Synchronize all major feature updates from releases 2.5.0, 2.6.0, and 2.7.0 into the English user documentation (`docs/guide/en/`), weaving them seamlessly into thematic chapters with diagrams, tables, and instructions, without version callout badges.

**Architecture:** Update documentation files topic-by-topic following the established Progressive Tiered Manual architecture. Each chapter integrates the corresponding new capabilities (tab locking, trackpad swipe, pinyin/filter-only quicksearch, custom masks, Lucide icons, ergonomic space calculation, editor vector toolbar, sandbox cloud storage, atomic saves) into its explanatory prose, ASCII diagrams, settings breakdowns, and keyboard shortcut reference tables.

**Tech Stack:** Markdown (GitHub Flavored Markdown, KaTeX, ASCII diagrams), PySide6/Qt6 ATBCmder commands reference.

**Spec:** `docs/superpowers/specs/2026-11-09-sync-guide-docs-2.5.0-2.7.0-design.md`

## Global Constraints
- Target files exclusively under `docs/guide/en/`.
- STRICTLY DO NOT add version callout badges like `> [!NOTE] Available since v2.7.0` (per user instruction).
- Maintain existing markdown styles, ASCII diagram conventions, table structures, and internal links.
- Command IDs, configuration keys, and default keyboard shortcuts must match the ATBCmder Python/Qt6 codebase verbatim.

## Review Focus
- Accurate shortcut notation: `Alt+Shift+Return` (`⌥⇧⏎`) for occupied space calculation, `Cmd+F10` for Show All Files, `Cmd+F11` for Show Custom Files.
- Exact tab locking terminology: `Lock this tab` (`*` indicator, opens child folders in adjacent tabs) and `Locked, but directory changes allowed` (resets to `base_path` on tab re-click/switch/root jump).
- Precise configuration keys: `quick_search.pinyin_search`, `quick_search.filter_only`, and `view.trackpad_swipe_navigation`.
- Text editor toolbar representation: ASCII UI diagram matches the compact vector icon layout with tooltip shortcut hints.
- No dangling anchors or broken markdown formatting.

---

### Task 1: Update Navigation, Tabs, QuickSearch, and File Masks in `navigation_and_tabs.md`

**Files:**
- Modify: `docs/guide/en/navigation_and_tabs.md`

**Interfaces:**
- Consumes: `docs/superpowers/specs/2026-11-09-sync-guide-docs-2.5.0-2.7.0-design.md`
- Produces: Updated `navigation_and_tabs.md` covering TC tab locking, adjacent tab opening, trackpad swipe history navigation, arbitrary-boundary pinyin quick search, filter-only mode, and `Cmd+F10`/`Cmd+F11` file masks.

- [x] **Step 1: Update Section 3.3 ("Tab Locking Modes") and Adjacent Tab Creation**
  - Update Section 3.3 to detail:
    1. **Lock this tab (`cm_SetTabOptionLock`)**: Tab path is frozen. Navigating into a folder leaves the locked tab intact and opens the destination in an adjacent tab immediately to the right. Displays an asterisk `*` in the tab title (e.g., `* Documents`).
    2. **Locked, but directory changes allowed (`cm_SetTabOptionLockWithSubdirs`)**: In-place browsing into child folders is allowed, but the tab automatically resets back to its locked base path (`base_path`) when switching tabs, re-clicking the tab header, clicking the root button, or restarting.
    3. **Unlock tab (`cm_SetTabOptionNormal`)**: Restores standard tab behavior.
  - Document **Adjacent Tab Opening**: new tabs opened via `Cmd+T`, duplicate tab, or locked tab redirection are placed immediately to the right of the active tab instead of appended to the end.

- [x] **Step 2: Add MacBook Trackpad Horizontal Swipe Navigation under History**
  - Under Section 6.1 ("Navigation History"):
    - Add documentation for native two-finger horizontal trackpad swipe gestures on the file list view:
      - Swipe Left: Back in folder history (`cm_ViewHistoryPrev`).
      - Swipe Right: Forward in folder history (`cm_ViewHistoryNext`).
    - Explain automatic focus switching to the swiped panel, horizontal dominance check, and momentum suppression.
    - Reference configuration option in **Options > File Views** (`view.trackpad_swipe_navigation`, default off).

- [x] **Step 3: Update Section 8.1 ("Quick Search") with Pinyin Matching and Filter-Only Mode**
  - Update Quick Search section:
    - **Arbitrary Character Boundary Pinyin Matching**: Matches Chinese pinyin initials and full pinyin syllables at any character boundary (e.g. `gz` matches `2024工作总结` or `【公司】工资表`). Enabled by default via `quick_search.pinyin_search`.
    - **Only Show Matching Items (Filter Mode)**: When `quick_search.filter_only` is toggled on in settings, typing in the panel acts as a live filter, hiding non-matching rows and restricting batch operations (`Select All`, `Copy`, `Move`, `Pack`) strictly to visible matches.

- [x] **Step 4: Add Section 8.2 ("File Masks & Custom Views")**
  - Document:
    - **Show All Files (`Cmd+F10` / `cm_SrcAllFiles`)**: Clears any active extension mask and quick filter, displaying all directory items.
    - **Show Custom Files / Extensions (`Cmd+F11` / `cm_SrcUserDef`)**: Opens an interactive prompt for glob patterns (`*.py;*.md`, `*.png`), prefilled with the active/last-used mask. Displays an active `Mask: <pattern>` indicator on the panel status bar.

- [x] **Step 5: Verify `navigation_and_tabs.md`**
  - Run markdown syntax and link verification to ensure no broken formatting.

- [x] **Step 6: Commit changes**
  ```bash
  git add docs/guide/en/navigation_and_tabs.md
  git commit -m "docs(guide): update navigation, tabs, quicksearch, and file masks in navigation_and_tabs.md"
  ```

---

### Task 2: Update Occupied Space Calculation and Data Integrity Safeguards in `file_operations.md`

**Files:**
- Modify: `docs/guide/en/file_operations.md`

**Interfaces:**
- Consumes: Task 1 and Spec
- Produces: Updated `file_operations.md` with `Alt+Shift+Return` ergonomics, instant `Esc` cancellation, and file operation safeguards.

- [x] **Step 1: Update Section 7.3 ("Occupied Space Calculation")**
  - Replace `Alt+Shift+Enter` with `Alt+Shift+Return` (`⌥⇧⏎` / `cm_CountDirContent`) across cheat sheet table, section header, and descriptive text.
  - Explain the macOS key mapping distinction: `Return` maps to the main alphanumeric keyboard Return key, avoiding keypad Enter issues.
  - Document that space calculation runs asynchronously in background workers and can be cancelled instantly with `Esc`.

- [x] **Step 2: Add Data Loss Safeguards & Atomic Overwrite Documentation**
  - Under Section 6 ("Collision Handling & Conflict Resolution") or Section 7:
    - Document **Atomic Overwrite via Temporary Replacement**: file operations write to a safe staging file before atomically replacing the destination, preventing half-written or corrupted files on cancellation or disk exhaustion.
    - Document **Symlink Move Safety**: Moving symbolic links preserves the link target without dereferencing or deleting underlying sources.
    - Document **Archive Symlink Safety**: Extraction of ZIP and 7z archives validates symlinks to prevent path traversal and symlink-over-directory collisions.

- [x] **Step 3: Update Keyboard Reference Table in `file_operations.md`**
  - Update row for `cm_CountDirContent` to reflect `⌥⇧⏎` (`Alt+Shift+Return`).

- [x] **Step 4: Verify `file_operations.md`**
  - Check file formatting and consistency.

- [x] **Step 5: Commit changes**
  ```bash
  git add docs/guide/en/file_operations.md
  git commit -m "docs(guide): update occupied space shortcut and atomic safeguards in file_operations.md"
  ```

---

### Task 3: Update Internal Code Editor Modernized Toolbar and Atomic Saves in `viewers_and_editors.md`

**Files:**
- Modify: `docs/guide/en/viewers_and_editors.md`

**Interfaces:**
- Consumes: Spec
- Produces: Modernized editor toolbar description and ASCII diagram in `viewers_and_editors.md`.

- [x] **Step 1: Update Section 4.1 ASCII Diagram and Description**
  - Replace the text-button toolbar ASCII diagram with the modern vector icon toolbar representation:
    ```
    ┌────────────────────────────────────────────────────────────────────────────────────────┐
    │  Edit: /Users/brainzhang/Projects/atbcmder/scripts/deploy.sh [*]                        │
    ├────────────────────────────────────────────────────────────────────────────────────────┤
    │  [💾] [📄] | [↩] [↪] | [🔍] [📝] | [↩] Wrap [123] Line [A] Font | [UTF-8 ▼]           │
    ├──────┬─────────────────────────────────────────────────────────────────────────────────┤
    ```
  - Document the modernized vector icon toolbar with tooltip shortcuts:
    - Save (`⌘S` / `Cmd+S`), Save As (`⇧⌘S` / `Shift+Cmd+S`), Undo (`⌘Z`), Redo (`⇧⌘Z`), Find (`⌘F`), Replace (`⌥⌘F`), Soft Wrap (`⌥W`), Line Numbering toggle, Font scale slider, Encoding selector.

- [x] **Step 2: Document Atomic Document Saving & Symlink Protection**
  - Explain that saving in the editor uses atomic temporary replacement (`.tmp` -> replace) to prevent truncation or data loss on power failure or crashes.
  - Document symlink preservation when saving edited symlinked configuration files.

- [x] **Step 3: Verify `viewers_and_editors.md`**
  - Check markdown formatting and links.

- [x] **Step 4: Commit changes**
  ```bash
  git add docs/guide/en/viewers_and_editors.md
  git commit -m "docs(guide): document modern vector editor toolbar and atomic saving in viewers_and_editors.md"
  ```

---

### Task 4: Update Network VFS Sandbox and Preferences in `network_and_vfs.md` & `preferences_and_customization.md`

**Files:**
- Modify: `docs/guide/en/network_and_vfs.md`
- Modify: `docs/guide/en/preferences_and_customization.md`

**Interfaces:**
- Consumes: Spec
- Produces: Updated cloud drive sandbox security and preferences documentation covering Lucide icons, trackpad navigation, and quick search modes.

- [x] **Step 1: Update `network_and_vfs.md` with App Store Sandbox Cloud Drives and SFTP Hardening**
  - In Section 6 ("Remote Network VFS"):
    - Add App Store Sandbox Cloud Drives subsection: Document native Security-Scoped Bookmarks flow for OneDrive, Google Drive, and iCloud Drive, enabling seamless folder access in sandboxed builds.
    - In Section 10 ("System & Security Alerts"): Document strict `~/.ssh/known_hosts` fingerprint verification in the SFTP connection layer before transmitting credentials.

- [x] **Step 2: Update `preferences_and_customization.md` with Lucide Icon System and Cache**
  - In Section 2.2 and Section 4 ("File Views"):
    - Document the **Semantic Lucide File-Type Icon System** providing high-definition vector icons across programming languages, documents, media, data, and archives.
    - Document the **Shared Singleton Icon Cache** eliminating redundant icon recreation and sustaining 60fps scrolling in massive directories.

- [x] **Step 3: Update `preferences_and_customization.md` with New Settings Options**
  - In Section 4 ("File Views"):
    - Add documentation for `view.trackpad_swipe_navigation`: "Swipe left/right with two fingers to go back/forward in folder history".
  - In Section 2.2 / Quick Search:
    - Add documentation for `quick_search.pinyin_search`: "Enable Chinese Pinyin abbreviation search (e.g. 'gz' for '工作'/'工资')".
    - Add documentation for `quick_search.filter_only`: "Only show matching files/directories (Filter mode)".

- [x] **Step 4: Verify `network_and_vfs.md` and `preferences_and_customization.md`**
  - Check formatting and links.

- [x] **Step 5: Commit changes**
  ```bash
  git add docs/guide/en/network_and_vfs.md docs/guide/en/preferences_and_customization.md
  git commit -m "docs(guide): update network sandbox and preferences with lucide icons, trackpad, and quicksearch"
  ```

---

### Task 5: Update Master Keyboard Shortcuts and FAQ Recipes in `keyboard_shortcuts.md` & `faq_howtos.md`

**Files:**
- Modify: `docs/guide/en/keyboard_shortcuts.md`
- Modify: `docs/guide/en/faq_howtos.md`

**Interfaces:**
- Consumes: Earlier tasks
- Produces: Fully synchronized keyboard shortcuts tables and real-world FAQ recipes.

- [x] **Step 1: Update `keyboard_shortcuts.md`**
  - Add `cm_SrcAllFiles` (`⌘F10` / `Cmd+F10`): Show all files (clear file mask and quick filter).
  - Add `cm_SrcUserDef` (`⌘F11` / `Cmd+F11`): Show custom files (filter by mask prompt).
  - Update `cm_CountDirContent` shortcut to `⌥⇧⏎` (`Alt+Shift+Return`).
  - Add Tab Locking actions (`cm_SetTabOptionLock`, `cm_SetTabOptionLockWithSubdirs`, `cm_SetTabOptionNormal`).
  - Add Trackpad Gestures row in Section 5: Two-finger horizontal swipe for directory history Back/Forward.

- [x] **Step 2: Update `faq_howtos.md`**
  - Update Everyday Problem-Solving Matrix row for Calculate Folder Space to `Alt+Shift+Return`.
  - Add FAQ Recipe: How to lock folder tabs and what the asterisk `*` symbol means.
  - Add FAQ Recipe: How to filter the active panel by custom file extension mask (`Cmd+F11`) and reset with `Cmd+F10`.
  - Add FAQ Recipe: How to enable and use MacBook trackpad horizontal swipe gestures for directory history.
  - Add FAQ item: How Chinese Pinyin quick search works with initials and full pinyin.

- [x] **Step 3: Verify `keyboard_shortcuts.md` and `faq_howtos.md`**
  - Verify formatting and table alignment.

- [x] **Step 4: Commit changes**
  ```bash
  git add docs/guide/en/keyboard_shortcuts.md docs/guide/en/faq_howtos.md
  git commit -m "docs(guide): update keyboard shortcuts tables and add FAQ recipes for 2.5-2.7 features"
  ```

---

### Task 6: Synchronize Highlights in `getting_started.md` & `index.md`, and End-to-End Doc Audit

**Files:**
- Modify: `docs/guide/en/getting_started.md`
- Modify: `docs/guide/en/index.md`

**Interfaces:**
- Consumes: Tasks 1-5
- Produces: Fully synchronized entry points and consistent user documentation portal.

- [x] **Step 1: Update `getting_started.md`**
  - In Section 2 ("Visual Tour & Screen Anatomy"):
    - Mention the Semantic Lucide Icon system in file panel elements.
    - Mention MacBook trackpad gestures alongside mouse and keyboard navigation.
    - Mention App Store sandbox cloud storage detection in Drive Switcher.

- [x] **Step 2: Update `index.md`**
  - Update feature highlights and overview badges to feature Lucide vector icons, TC tab locking, trackpad swipe history, and pinyin/mask filtering.
  - Verify all chapter links and descriptions match the updated chapter contents.

- [x] **Step 3: Run comprehensive end-to-end documentation audit**
  - Check for any broken markdown links or unclosed formatting blocks.
  - Verify all mentioned command IDs (`cm_*`) exist in `src/atbcmder/core/commands/`.
  - Ensure zero `> [!NOTE] Available since v2.7.0` badges were added anywhere.

- [x] **Step 4: Commit changes**
  ```bash
  git add docs/guide/en/getting_started.md docs/guide/en/index.md
  git commit -m "docs(guide): update getting started and index highlights with complete feature parity"
  ```
