# ATBCmder Help Documentation Overhaul Design (v1.7.0)

## 1. Objective & Background

The existing user manual in `docs/guide/en/` was drafted during initial 0.1 development. Since then, ATBCmder has matured to version 1.7.0, adding dozens of production-grade features:
- Side-by-side File Diff (`cm_CompareContents`)
- Directory Synchronization (`cm_SyncDirs`)
- Batch Multi-Rename Tool (`cm_MultiRename`)
- Universal Lister & Built-in Code Editor (`F3` / `F4`) with Audio/Video/PDF/Hex/Image inspection
- Checksum Calculation & Verification (MD5, SHA, CRC32, SFV)
- File Split & Combine
- Secure Wipe (multi-pass shredding)
- Network VFS Connection Manager (FTP, SFTP, WebDAV, SMB)
- Background Operations Queue Viewer
- macOS App Sandbox onboarding & filesystem permissions

This document defines the architecture, chapter breakdown, audience tiering model, and technical reference matrix to rebuild the English help documentation in `docs/guide/en/`.

---

## 2. Target Audience & Content Stratification Model

The documentation uses a **Progressive Tiered Topic Model (Option A)** within a 10-chapter modular layout:

```
┌────────────────────────────────────────────────────────┐
│               Chapter Header & TL;DR                   │
├────────────────────────────────────────────────────────┤
│  1. Visual Quickstart (Beginner Users / 小白用户)       │
│     - Concept explained without technical jargon       │
│     - Mouse, Middle Toolbar, Menu, and Drag-and-Drop   │
│     - Visual callouts and screenshot pointers          │
├────────────────────────────────────────────────────────┤
│  2. Step-by-Step Practical Recipes                     │
│     - Concrete real-world tasks (2-3 scenarios)        │
├────────────────────────────────────────────────────────┤
│  3. ⚡ Pro Tips & Deep Dive (Power Users / 专业用户)     │
│     - Dual shortcut matrix (macOS Cmd + Commander Fn)  │
│     - Regex tokens, octal permissions, VFS URIs        │
│     - Internal command IDs (cm_*) for hotkey mapping   │
├────────────────────────────────────────────────────────┤
│  4. Safety & macOS System Alerts                       │
│     - [!NOTE] macOS Sandbox, Fn key guidance           │
│     - [!WARNING] Overwrite, Wipe, and Mirror actions   │
└────────────────────────────────────────────────────────┘
```

---

## 3. Platform & Keyboard Shortcut Notation

1. **Dual-Matrix Representation**: Every keybinding is shown with both macOS native conventions and classic Commander function keys:
   - Example: `F5` / `Fn+F5` (or `Cmd+C` → `Cmd+V`) for Copy
   - Example: `Backspace` or `Ctrl+PgUp` (or `Cmd+Up`) for Parent Directory
   - Example: `Enter` or `Cmd+Down` to Open
2. **Mac Function Key Tip Box**: Prominently featured in `getting_started.md` and `keyboard_shortcuts.md`:
   - Explains the `Fn` modifier requirement on Apple keyboards.
   - Provides instructions to enable "Use F1, F2, etc. keys as standard function keys" in macOS System Settings.
3. **Apple Modifier Glyphs**: Uses standard symbols alongside text for quick scanning (`⌘` Command, `⌥` Option, `⇧` Shift, `⌃` Control).

---

## 4. File Architecture & Directory Structure

All files reside under `docs/guide/en/`:

```
docs/guide/en/
├── index.md                          # Master Portal & Visual Showcase
├── getting_started.md                # Dual-Panel Philosophy, UI Tour, macOS Sandbox
├── navigation_and_tabs.md            # Tabs, Favorites, Hotlists, Tree & Flat Views
├── file_operations.md                # Daily Ops, Symlinks, Permissions, Conflict, Queue
├── viewers_and_editors.md            # Quick View, Universal Lister (F3), Code Editor (F4)
├── power_tools.md                    # Multi-Rename, Diff, Sync, Search, Checksums, Wipe
├── network_and_vfs.md                # Archive VFS & Repacking, Remote VFS (FTP/SFTP/WebDAV/SMB)
├── preferences_and_customization.md  # Hotkeys, Auto-Refresh, Associations, Backup/Export
├── keyboard_shortcuts.md             # Complete Dual-Matrix Reference Table
├── faq_howtos.md                     # Step-by-step Recipes & Troubleshooting Guide
├── download.md                       # Download and Installation Information
├── privacy_policy.md                 # Privacy and Zero Data Collection Policy
└── images/                           # Screenshots and diagrams
```

---

## 5. Detailed Chapter Specifications

### 5.1 `index.md` — The Gateway to ATBCmder
- **Hero & Badge**: ATBCmder v1.7.0 for macOS (Universal Binary for Apple Silicon M-Series and Intel x86_64).
- **Core Value Proposition**: Why dual-panel file management eliminates overlapping Finder windows and accelerates file management.
- **Interface Showcase**: Visual overview diagram labeling Menu Bar, Breadcrumb Bar, Dual Panels, Middle Toolbar, Status Bar, and Drive Space Meter.
- **Audience Navigation Pathways**:
  - *New to Dual-Panel?* Quick paths to `getting_started.md`, `file_operations.md`, and `viewers_and_editors.md`.
  - *Migrating from Total Commander / Double Commander?* Quick paths to `keyboard_shortcuts.md`, `power_tools.md`, and `network_and_vfs.md`.
- **Master Table of Contents**: Clear descriptions and direct links to all chapters.

### 5.2 `getting_started.md` — Fundamentals & macOS Setup
- **The Dual-Panel Philosophy**: Active (Source) Panel vs. Inactive (Target) Panel. Clear explanation of directional operations (Copy/Move from Active to Inactive). Visual cues (border highlight, tab indicator).
- **Interface Anatomy**:
  - *Top Main Toolbar & Menu Bar*: Common actions.
  - *Breadcrumb Bar*: Clickable path components with directory drop-down menus.
  - *Middle Toolbar*: Vertical action strip (View, Edit, Copy, Move, MkDir, Delete, Wipe, Swap) and draggable panel splitter.
  - *Status Bar*: Drive volume storage meter (used/free space bar).
- **macOS App Sandbox & Permissions**:
  - Explaining Apple's sandbox security model.
  - Using `cm_GrantFilesystemAccess` to select root `/` or user home `~` and grant persistent Security-Scoped Bookmarks.
- **Language & Theme**: Automatic system matching, manual override across 30+ languages without restart; Dark and Light mode support.
- **⚡ Pro Tips**: Remembering splitter ratios (`cm_ConfigSavePos`), toggling horizontal dual-panel layout (`cm_HorizontalFilePanels`).

### 5.3 `navigation_and_tabs.md` — Fluid Navigation & Organization
- **Basic Navigation**: Mouse clicks, breadcrumbs, parent folder (`Backspace` / `Ctrl+PgUp`), root directory (`Ctrl+\`), home directory (`Ctrl+Shift+Home`).
- **Folder Tabs**: Create (`Cmd+T`), Close (`Cmd+W`), Close duplicates (`cm_CloseDuplicateTabs`), Rename tab, Copy all tabs to opposite panel (`cm_CopyAllTabsToOpposite`).
- **Favorite Tabs**: Saving full dual-panel tab layouts as named sets (`cm_SaveFavoriteTabs`, `cm_LoadFavoriteTabs`) and switching between project workspaces.
- **Directory Hotlists (Bookmarks)**: Instant bookmark popup (`Ctrl+D`) with real-time fuzzy search; hotlist configuration (`Ctrl+Shift+D`).
- **History & Drives**: Navigation Back/Forward (`Cmd+[` / `Cmd+]`), popup history (`Alt+F8`), Drive switcher (`Alt+D`, `Alt+F1`, `Alt+F2`).
- **Panel View Modes**:
  - Brief View (`Ctrl+F1`), Full Columns View (`Ctrl+F2`), Thumbnails View (`Ctrl+Shift+F1`).
  - Tree View (Replace, Split, Both Panels).
  - Branch / Flat View (`Cmd+B`): Recursive flat view of all nested files with async streaming.
- **⚡ Pro Tips**: In-panel Quick Search overlay (`Ctrl+S`), auto-fitting column width modes (Max text width vs Average vs Fixed).

### 5.4 `file_operations.md` — Daily Operations & Queue Management
- **Core Operations**: Copy (`F5`), Move (`F6`), New Directory (`F7`), Delete to Trash (`F8` / `Delete` / `Cmd+Backspace`).
- **Inline Quick Rename**: In-place filename rename (`F2` / `Shift+F6`).
- **Selection Techniques**: Select All (`Cmd+A`), Invert Selection (`Num*`), Wildcard selection (`Num+`, e.g., `*.png;*.jpg`), Extension selection (`Shift+Num+`), Range selection (`Shift+Arrows`).
- **Drag-and-Drop Interoperability**: Between panels, to/from macOS Finder, and external editors.
- **Collision Handling**: Overwrite prompt with granular options (Overwrite, Skip, Auto-Rename with counter, Overwrite Older, Cancel).
- **⚡ Pro Tips**:
  - Symbolic Links and Hard Links (`cm_SymLink`, `cm_HardLink`).
  - File Permissions & Attributes (`Alt+Enter` / `cm_SetFileProperties`): UNIX chmod octal, permission matrix, timestamps.
  - Occupied Space Calculation (`cm_CalculateSpace` / `Alt+Shift+Enter`).
  - **Background Operations Queue** (`cm_OperationsPanel`): Managing async file transfers, pause/resume, speed limit, and error recovery.

### 5.5 `viewers_and_editors.md` — Universal Lister & Integrated Media
- **Quick View Panel (`Ctrl+Q` / `Cmd+Q`)**: Real-time live preview in the opposite panel with debouncing; symmetric flip when switching focus.
- **Universal Lister (`F3` / `Fn+F3`)**:
  - *Code & Text*: Syntax highlighting via Pygments, encoding selector (UTF-8, GBK, ISO), line wrapping toggle.
  - *Hex Viewer*: Byte-level inspection for binary files (`cm_ViewHex`).
  - *Image Viewer & Editor*: Zoom, pan, rotate, EXIF metadata viewer, crop and resize.
  - *Audio Player*: Playlist queuing, seek bar, and **Background Playback Mode** (play music in background with panel indicator while browsing files).
  - *Video Player*: Integrated video playback.
  - *PDF Viewer*: Continuous scrolling, bookmarks/outline sidebar, in-document text search.
- **Internal Text Editor (`F4` / `Shift+F4` for new file)**: Line numbers, search and replace bar, syntax highlighting, auto-indent.
- **⚡ Pro Tips**: Appending files to the background audio player via `F3`; custom file association overrides in Preferences.

### 5.6 `power_tools.md` — Power Tools & Automation
- **Batch Multi-Rename Tool (`Ctrl+M` / `cm_MultiRename`)**:
  - Pattern tokens: `[N]` (name), `[E]` (extension), `[C]` (counter with padding/step), `[YMD]` (date/time).
  - Case transformations (lowercase, uppercase, title case).
  - Regular expressions (RegEx) matching and group substitution (`$1`, `$2`).
  - Real-time preview grid and saved presets.
- **Side-by-Side File Diff (`Meta+Shift+F12` / `cm_CompareContents`)**: Visual two-pane file comparison with syntax colors, difference highlights, and jump-to-difference navigation.
- **Directory Synchronization (`Shift+F12` / `cm_SyncDirs`)**: Compare folder trees by date/size/content; preview sync actions; asymmetric and symmetric copy directions.
- **Advanced File Search (`Alt+F7` / `cm_Search`)**:
  - Wildcards and RegEx for filenames and directory paths.
  - In-file text and hex search with encoding selection.
  - Date range, size range, and attribute filters.
  - Search inside archives (ZIP, 7z, TAR).
  - **Feed to Listbox**: Export search hits into a temporary virtual panel for batch operations.
- **Spotlight & Semantic Commands**:
  - macOS Spotlight Search (`Ctrl+Shift+F`).
  - Natural language Semantic Command (`/`): e.g., `/larger than 10MB`, `//today modified pdf`, `/history`, `/help`.
- **File Utilities**:
  - Split & Combine Files (`cm_FileSpliter`, `cm_FileLinker`): Split into custom chunks and rejoin `.001` slices with CRC checks.
  - Checksum Calculate & Verify (`cm_CheckSumCalc`, `cm_CheckSumVerify`): MD5, SHA-1, SHA-256, SHA-512, CRC32, `.sfv` files.
  - Secure Wipe (`cm_Wipe`): Multi-pass permanent deletion.
  - Embedded Terminal (`Ctrl+J` / `cm_RunTerm`): Open terminal directly in current directory.

### 5.7 `network_and_vfs.md` — Virtual File Systems & Remote Storage
- **VFS Architecture**: Unified `vfs://` URI abstraction treating archives and remote servers just like local folders.
- **Archive VFS**:
  - In-place navigation of `.zip`, `.tar`, `.7z`, `.tar.gz`, `.tar.bz2`, `.tar.xz`.
  - Previewing and copying files out without extraction.
  - **Live Repacking**: Edit a file inside an archive (`F4`), save, and ATBCmder detects changes and prompts to repack the archive.
  - Packing files (`Alt+F5`): Password encryption, compression level, multi-volume archives.
- **Network VFS**:
  - Supported protocols: **FTP**, **SFTP** (SSH password & private keys), **WebDAV** (Nextcloud/ownCloud/NAS), **SMB/Samba** (Windows and macOS network shares).
  - Quick Connect (`cm_NetworkConnect`) vs. Connection Manager (`cm_ManageConnections`).
  - Credential safety (passwords not written in cleartext XML).
- **⚡ Pro Tips**: Managing remote transfers in the background queue, handling connection drops.

### 5.8 `preferences_and_customization.md` — Configuration & Fine-Tuning
- **Options Dialog (`Cmd+,` / `cm_Options`)**: Navigation across all configuration pages.
- **Hotkey Editor**: Searching commands, binding Primary and Secondary shortcuts, automated conflict warnings.
- **File Views & Columns**: Auto-fitting column modes, font customization, thumbnail sizing and cache management.
- **Auto-Refresh Configuration**: Event triggers (create/delete/modify), polling interval, disable-when-backgrounded toggle, path exclusion list.
- **File Associations**: Defining custom viewers/editors for specific extensions.
- **Configuration Portability**: Exporting configuration (`cm_ExportConfiguration`), importing configuration (`cm_ImportConfiguration`), locating config XML (`cm_OpenConfigDirectory`).

### 5.9 `keyboard_shortcuts.md` — Master Shortcut Reference
- **Categorized Dual-Matrix Tables**: Command ID | Action Description | macOS Shortcut | Classic Commander (`Fn`) Shortcut.
- **Complete Categories**: File Operations, Selection & Marking, Navigation, View & Sort, Tabs & Window, Power Tools, System & Help.
- **macOS Keyboard Callout**: Guide to `Fn` key usage on Mac keyboards and the "Use F1, F2, etc. keys as standard function keys" macOS setting.

### 5.10 `faq_howtos.md` — Real-World Recipes & Troubleshooting
- **Step-by-Step Practical Recipes**:
  1. *How to compare and sync two backup folders.*
  2. *How to batch rename camera photos with dates and sequence numbers.*
  3. *How to connect to a home/office NAS over SMB or SFTP.*
  4. *How to edit a configuration file directly inside a remote `.zip` archive.*
  5. *How to find and delete large duplicate files across subdirectories.*
- **Troubleshooting Guide**:
  * Fixing macOS "Permission Denied" / sandbox access issues.
  * Resolving auto-refresh issues on network or external drives.
  * Safely resetting configuration to defaults or running in isolated test mode (`ATBCmder_test.sh`).

---

## 6. Spec Self-Review

1. **Placeholder scan**: No "TBD", "TODO", or vague placeholder text exists.
2. **Internal consistency**: Chapter titles, internal command IDs, and keyboard shortcut conventions are consistent across all sections.
3. **Scope check**: Focuses exclusively on rewriting and restructuring the English user documentation in `docs/guide/en/`.
4. **Ambiguity check**: The audience layering (Visual Quickstart -> Recipes -> Pro Tips) is clearly specified for each chapter.
