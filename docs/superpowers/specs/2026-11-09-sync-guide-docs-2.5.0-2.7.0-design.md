# Design: Sync Major Feature Updates (v2.5.0 - v2.7.0) to Guide Documentation

## Intent and Why
Between versions 2.5.0 and 2.7.0, ATBCmder introduced major enhancements across tab management, trackpad navigation, file filtering, Chinese Pinyin search, icon rendering, space calculation ergonomics, editor toolbars, and file operation safeguards.
While raw release notes were recorded in `download.md`, the primary thematic user guide (`docs/guide/en/`) must be updated so that users navigating through specific feature chapters find accurate, up-to-date instructions, diagrams, and shortcut references.

## User Decision & Approaches
- **Approach 1 (Selected)**: Deeply integrate all new features and configurations into their respective thematic guide chapters (`navigation_and_tabs.md`, `file_operations.md`, `viewers_and_editors.md`, `network_and_vfs.md`, `preferences_and_customization.md`, `keyboard_shortcuts.md`, `faq_howtos.md`, `getting_started.md`, `index.md`).
- **Approach 2 (Rejected)**: Create an isolated "What's New in 2.5.0-2.7.0" document. Rejected because it fragments documentation and leaves the main topical chapters stale.
- **Formatting Constraint**: Per user instruction, do NOT include version callout badges like `> [!NOTE] Available since v2.7.0`. The documentation should read as a unified, seamless, modern guide for the current release.

## Detailed Content & File Mapping

### 1. `docs/guide/en/navigation_and_tabs.md`
- **Tab Locking & Adjacent Opening**:
  - Update Section 3.3 ("Tab Locking Modes"):
    - Document the two Total Commander lock modes:
      1. **Lock this tab (`locked`)**: Tab path is locked; any directory navigation opens in an immediately adjacent new tab (or reuses a matching tab). Tab title displays an asterisk `*` badge (e.g. `* Documents`).
      2. **Locked, but directory changes allowed (`locked_with_subdirs`)**: Allows browsing subdirectories within the current tab, but automatically resets back to the locked `base_path` when switching tabs, re-clicking the tab header, jumping to root, or restarting.
    - Document **Adjacent Tab Opening**: newly created tabs (`Cmd+T`, duplicate tab, locked tab navigation) are inserted immediately to the right of the active tab rather than appended to the end of the strip.
    - Tab context menu actions: "Unlock tab", "Lock this tab", "Locked, but directory changes allowed".
- **MacBook Trackpad Horizontal Swipe Navigation**:
  - Add Section under History Navigation: Native two-finger horizontal trackpad swipe gestures on the file list view:
    - Swipe Left: Navigate Back (`cm_ViewHistoryPrev`).
    - Swipe Right: Navigate Forward (`cm_ViewHistoryNext`).
    - Features intelligent debounce, horizontal velocity dominance, and automatic panel focus before navigation.
    - Configuration: Configurable in **Options > File Views** (`view.trackpad_swipe_navigation`, default off).
- **QuickSearch Pinyin Matching & Filter-Only Mode**:
  - Expand Section 5.3 ("Quick Search"):
    - **Arbitrary Character Boundary Pinyin Matching**: Matches Chinese pinyin initials and full pinyin at any character boundary (e.g. typing `gz` matches `2024工作总结` or `公司工资表`). Configurable via `quick_search.pinyin_search` (default on).
    - **Filter-Only Mode**: Introduce `quick_search.filter_only` option ("Only show matching files/directories"). When enabled, typing directly in the panel hides non-matching rows in real time (like Quick Filter) rather than solely moving the cursor.
- **Show Menu / File Masks**:
  - Expand Section 5.4 ("File Masks & Custom Views"):
    - **Show All Files (`Cmd+F10` / `cm_SrcAllFiles`)**: Clears any active extension mask or quick filter, displaying all files.
    - **Show Custom Files / Extensions (`Cmd+F11` / `cm_SrcUserDef`)**: Prompts for a glob filter mask (e.g. `*.py;*.md`, `*.png`), prefilled with the active or last-used mask; displays a `Mask: <pattern>` indicator on the panel status bar.

### 2. `docs/guide/en/file_operations.md`
- **Occupied Space Calculation Ergonomics**:
  - Update Section 7.3: Correct shortcut to `Alt+Shift+Return` (`⌥⇧⏎` / `cm_CountDirContent`). Explain that `Return` targets macOS main keyboard Return key without relying on numeric keypad Enter.
  - Document asynchronous non-blocking calculation with instant `Esc` cancellation.
- **File Operation Safeguards & Data Integrity**:
  - Document atomic file overwrite safeguards via temporary file creation and atomic replacement, preventing partial writes or truncations.
  - Safe symlink relocation in copy/move operations preventing source data loss.
  - Secure archive extraction (7z / ZIP) preventing path traversal and symlink collision attacks.

### 3. `docs/guide/en/viewers_and_editors.md`
- **Text Editor Modern Vector Toolbar (`EditorWindow` / `F4`)**:
  - Update Section 4 ASCII diagram and feature breakdown:
    - Sleek compact vector icon toolbar replacing legacy text buttons.
    - Integrated tooltips displaying action names and keyboard shortcuts (Save `⌘S`, Save As `⇧⌘S`, Undo `⌘Z`, Redo `⇧⌘Z`, Find `⌘F`, Replace `⌥⌘F`, Soft Wrap `⌥W`, Line Numbers, Encoding Selector).
    - Atomic document saving using temporary file swap to eliminate file corruption.

### 4. `docs/guide/en/network_and_vfs.md`
- **App Store Sandbox Cloud Drives**:
  - Document security-scoped bookmark workflow for OneDrive and third-party cloud mounts in macOS App Store sandboxed builds.
- **Security & Integrity**:
  - Document SFTP strict `known_hosts` verification before authentication in `fsspec` network layer.

### 5. `docs/guide/en/preferences_and_customization.md`
- **Appearance & Icons**:
  - Document the **Semantic Lucide Icon System** covering code, documents, media, data, configurations, and archives.
  - Document the high-efficiency shared singleton icon cache ensuring 60fps scrolling performance across massive directories.
- **File Views Configuration**:
  - Add option description for `view.trackpad_swipe_navigation` (Enable horizontal trackpad swipe gestures for history navigation).
- **Quick Search Configuration**:
  - Add option descriptions for `quick_search.pinyin_search` (Enable Chinese Pinyin abbreviation and syllable matching) and `quick_search.filter_only` (Only show matching files and directories).

### 6. `docs/guide/en/keyboard_shortcuts.md`
- Update table and sections with:
  - `cm_SrcAllFiles` (`⌘F10` / `Cmd+F10`): Show all files (clear file mask).
  - `cm_SrcUserDef` (`⌘F11` / `Cmd+F11`): Show custom files / file mask prompt.
  - `cm_CountDirContent` (`⌥⇧⏎` / `Alt+Shift+Return`): Calculate directory occupied space.
  - Tab locking context menu actions.
  - Trackpad Gesture section: Add two-finger horizontal swipe for Back/Forward history navigation.

### 7. `docs/guide/en/faq_howtos.md`
- Add practical recipes:
  - How to lock folder tabs and interpret the asterisk `*` badge.
  - How to filter current folder by extension using `Cmd+F11`.
  - How to enable and use trackpad gestures for browsing history.
  - How Chinese Pinyin quick search works.

### 8. `docs/guide/en/getting_started.md` & `index.md`
- Update feature highlights and overview text to reflect the Lucide icon system, enhanced tabs, trackpad gestures, and modern editor toolbar.

## Verification
- Verify all modified markdown files render cleanly without broken links or unclosed formatting tags.
- Verify command IDs and keyboard shortcuts against the codebase (`src/atbcmder/core/commands/`).
