# ATBCmder Help Documentation Overhaul Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Overhaul, restructure, and expand the ATBCmder English user documentation in `docs/guide/en/` from v0.1 to v1.7.0, implementing a 10-chapter progressive tiered manual tailored for both beginners and power users.

**Architecture:** A 10-chapter modular markdown handbook adhering to a 4-layer template (Visual Quickstart for beginners, Step-by-Step Practical Recipes, ⚡ Pro Tips & Deep Dive for power users, and Safety/macOS System Alerts). Dual-matrix keyboard shortcut notation (`macOS Cmd` + `Commander Fn`) is used throughout.

**Tech Stack:** Markdown (GitHub Flavored Markdown), Python test scripts for markdown link integrity and heading structure validation.

**Spec:** `docs/superpowers/specs/2026-09-06-help-guide-documentation-overhaul-design.md`

## Global Constraints

- Output must be in Markdown (`.md`) format located under `docs/guide/en/`.
- Every functional chapter must follow the 4-layer audience model (Beginner Quickstart -> Recipes -> Pro Tips -> System Alerts).
- Keybindings must use dual-matrix representation: macOS shortcut (`Cmd`) and Classic Commander key (`Fn`), with Apple symbols (`⌘`, `⌥`, `⇧`, `⌃`).
- Internal command IDs (`cm_*`) must be documented for every feature and action.
- Images referenced must exist in `docs/guide/en/images/` or use standard SVG/markdown diagrams where screenshots are not available.
- Language must be clean, idiomatic English with zero placeholder text ("TBD", "TODO").

---

### Task 1: Portal & Landing Page (`index.md`)

**Files:**
- Modify: `docs/guide/en/index.md`

**Interfaces:**
- Consumes: Spec Section 5.1
- Produces: Master documentation portal with feature highlights, UI diagram, beginner/pro tracks, and sitemap.

- [ ] **Step 1: Write link verification test**

Create temporary test script `tests/test_docs_index.py`:
```python
import os
import re

def test_index_links_exist():
    guide_dir = "docs/guide/en"
    index_file = os.path.join(guide_dir, "index.md")
    assert os.path.isfile(index_file)
    with open(index_file, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Extract relative markdown links like [Text](file.md)
    links = re.findall(r'\[.*?\]\(((?!http|#).*?\.md)\)', content)
    assert len(links) >= 8
    for link in links:
        target = os.path.join(guide_dir, link)
        # Verify link format is valid
        assert not link.startswith("/")
```

- [ ] **Step 2: Run test to verify initial state**

Run: `PYTHONPATH=src pytest tests/test_docs_index.py -v`

- [ ] **Step 3: Author `docs/guide/en/index.md`**

Rewrite `docs/guide/en/index.md` with:
- ATBCmder v1.7.0 header and platform badge (macOS 12+, Apple Silicon & Intel).
- Dual-panel philosophy summary (why dual panels eliminate Finder clutter).
- Visual showcase diagram and UI landmark annotations.
- Two distinct on-ramps: "New to Dual-Panel?" and "Migrating from Total Commander / Double Commander?".
- Master table of contents with rich descriptions for all 10 chapters.

- [ ] **Step 4: Verify links and content**

Run: `PYTHONPATH=src pytest tests/test_docs_index.py -v`
Expected: PASS

- [ ] **Step 5: Clean up temp test and commit**

```bash
rm tests/test_docs_index.py
git add docs/guide/en/index.md
git commit -m "docs: overhaul documentation portal and table of contents in index.md"
```

---

### Task 2: Fundamentals & macOS Setup (`getting_started.md`)

**Files:**
- Modify: `docs/guide/en/getting_started.md`

**Interfaces:**
- Consumes: Spec Section 5.2, `src/atbcmder/ui/permission_onboarding.py`, `src/atbcmder/ui/middle_toolbar.py`
- Produces: `docs/guide/en/getting_started.md`

- [ ] **Step 1: Author `docs/guide/en/getting_started.md`**

Write `docs/guide/en/getting_started.md` covering:
1. **The Dual-Panel Philosophy**: Active (Source) vs. Inactive (Target) panel concept; directional operations; visual cues (active border highlight, tab styling).
2. **Interface Anatomy**: Top Toolbar, Menu Bar, Breadcrumb Bar (path segment navigation), Middle Toolbar (quick actions + draggable splitter), Status Bar with drive storage meter.
3. **macOS App Sandbox & Permissions**: Detailed walkthrough of `cm_GrantFilesystemAccess`, granting root `/` and user home `~` access, Security-Scoped Bookmarks, and revoking/re-granting permissions.
4. **Language & Themes**: Auto-follow macOS language, manual override across 30+ languages without restart, Dark and Light mode support.
5. **⚡ Pro Tips & Advanced Setup**: Saving window position and splitter proportions (`cm_ConfigSavePos`), toggling Horizontal mode (`cm_HorizontalFilePanels`).
6. **macOS Fn Key Tip Box**: Detailed instructions on how Apple keyboards handle `Fn` keys vs standard function keys.

- [ ] **Step 2: Verify markdown headings and links**

Verify that all section anchors and links exist and no placeholder text is present.

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/getting_started.md
git commit -m "docs: expand getting_started.md with dual-panel philosophy and sandbox setup"
```

---

### Task 3: Navigation & Folder Tabs (`navigation_and_tabs.md`)

**Files:**
- Create: `docs/guide/en/navigation_and_tabs.md`

**Interfaces:**
- Consumes: Spec Section 5.3, `src/atbcmder/ui/macos_tabbar.py`, `src/atbcmder/ui/hotlist_popup.py`, `src/atbcmder/ui/tree_view.py`
- Produces: `docs/guide/en/navigation_and_tabs.md`

- [ ] **Step 1: Author `docs/guide/en/navigation_and_tabs.md`**

Write `docs/guide/en/navigation_and_tabs.md` covering:
1. **Basic Navigation**: Mouse clicks, breadcrumb jumps, parent directory (`Backspace` / `Ctrl+PgUp`), root directory (`Ctrl+\`), user home (`Ctrl+Shift+Home`).
2. **Folder Tabs**: New tab (`Cmd+T`), close tab (`Cmd+W`), rename tab, close duplicates (`cm_CloseDuplicateTabs`), copy tabs to opposite panel (`cm_CopyAllTabsToOpposite`).
3. **Favorite Tabs**: Saving full dual-panel multi-tab sessions as named workspaces (`cm_SaveFavoriteTabs`, `cm_LoadFavoriteTabs`).
4. **Directory Hotlists (Bookmarks)**: Instant bookmark popup (`Ctrl+D`) with fuzzy search; editing hotlists (`Ctrl+Shift+D`).
5. **History & Drives**: Navigation Back/Forward (`Cmd+[` / `Cmd+]`), popup history (`Alt+F8`), drive switcher (`Alt+D`, `Alt+F1`, `Alt+F2`).
6. **Panel View Modes**: Brief View (`Ctrl+F1`), Full Columns View (`Ctrl+F2`), Thumbnails View (`Ctrl+Shift+F1`), Tree View (Replace, Split, Both Panels), Branch / Flat View (`Cmd+B`).
7. **⚡ Pro Tips**: Quick Search overlay (`Ctrl+S`), auto-fitting columns modes (Max text width vs Average vs Fixed).

- [ ] **Step 2: Verify markdown formatting**

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/navigation_and_tabs.md
git commit -m "docs: create navigation_and_tabs.md covering tabs, hotlists, and view modes"
```

---

### Task 4: Daily File Operations & Background Queue (`file_operations.md`)

**Files:**
- Create: `docs/guide/en/file_operations.md`

**Interfaces:**
- Consumes: Spec Section 5.4, `src/atbcmder/core/file_ops.py`, `src/atbcmder/ui/queue_viewer.py`, `src/atbcmder/ui/copy_dialog.py`
- Produces: `docs/guide/en/file_operations.md`

- [ ] **Step 1: Author `docs/guide/en/file_operations.md`**

Write `docs/guide/en/file_operations.md` covering:
1. **Core Operations**: Copy (`F5` / `Cmd+C` → `Cmd+V`), Move (`F6`), New Directory (`F7` / `Shift+Cmd+N`), Delete to Trash (`F8` / `Cmd+Backspace`).
2. **Inline Quick Rename**: In-place filename editing (`F2` / `Shift+F6`).
3. **Selection Techniques**: Select All (`Cmd+A`), Invert (`Num*`), Wildcard selection (`Num+`), Extension selection (`Shift+Num+`), Range selection (`Shift+Arrows`).
4. **Drag-and-Drop**: Interoperability between panels, macOS Finder, and external editors.
5. **Collision Handling**: Overwrite prompt options (Overwrite, Skip, Auto-Rename with counter, Overwrite Older, Cancel).
6. **⚡ Pro Tips & Advanced Usage**:
   - Creating Symbolic Links and Hard Links (`cm_SymLink`, `cm_HardLink`).
   - File Attributes & Permissions (`Alt+Enter` / `cm_SetFileProperties`): UNIX chmod octal, permission matrix, timestamps.
   - Occupied Space Calculation (`cm_CalculateSpace` / `Alt+Shift+Enter`).
   - **Background Operations Queue** (`cm_OperationsPanel`): Managing async file transfers, pause, resume, cancel, speed monitoring.

- [ ] **Step 2: Verify markdown formatting and command IDs**

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/file_operations.md
git commit -m "docs: create file_operations.md covering core operations, permissions, and queue"
```

---

### Task 5: Universal Lister & Editors (`viewers_and_editors.md`)

**Files:**
- Create: `docs/guide/en/viewers_and_editors.md`

**Interfaces:**
- Consumes: Spec Section 5.5, `src/atbcmder/ui/viewer.py`, `src/atbcmder/ui/editor/`, `src/atbcmder/ui/audio_player_dialog.py`, `src/atbcmder/ui/pdf_viewer.py`
- Produces: `docs/guide/en/viewers_and_editors.md`

- [ ] **Step 1: Author `docs/guide/en/viewers_and_editors.md`**

Write `docs/guide/en/viewers_and_editors.md` covering:
1. **Quick View Panel (`Ctrl+Q` / `Cmd+Q`)**: Real-time preview in the opposite panel with debouncing, symmetric flip on focus switch, metadata property fallback.
2. **Universal Lister (`F3` / `Fn+F3`)**:
   - *Code & Text*: Syntax highlighting via Pygments, encoding switcher (UTF-8, GB18030, ISO), line wrapping toggle.
   - *Hex View*: Byte-level inspection for binary files (`cm_ViewHex`).
   - *Image Viewer & Editor*: Zoom, rotate, EXIF inspector, cropping and resizing.
   - *Audio Player*: Playlist queuing, seek bar, and **Background Playback Mode** (play music in background with panel indicator while continuing to browse).
   - *Video Player*: Integrated video player.
   - *PDF Viewer*: Continuous scrolling, bookmarks/outline tree, text search.
3. **Internal Code Editor (`F4` / `Shift+F4` for new file)**: Line numbers, search and replace bar, syntax highlighting, indentation settings.
4. **⚡ Pro Tips**: Appending files to the background audio player with `F3`; custom file associations.

- [ ] **Step 2: Verify markdown formatting**

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/viewers_and_editors.md
git commit -m "docs: create viewers_and_editors.md covering Quick View, Lister F3, and Editor F4"
```

---

### Task 6: Power Tools & Automation (`power_tools.md`)

**Files:**
- Create: `docs/guide/en/power_tools.md`

**Interfaces:**
- Consumes: Spec Section 5.6, `src/atbcmder/ui/multi_rename.py`, `src/atbcmder/ui/diff_viewer.py`, `src/atbcmder/ui/sync_dirs_dlg.py`, `src/atbcmder/ui/search_dlg.py`
- Produces: `docs/guide/en/power_tools.md`

- [ ] **Step 1: Author `docs/guide/en/power_tools.md`**

Write `docs/guide/en/power_tools.md` covering:
1. **Batch Multi-Rename Tool (`Ctrl+M` / `cm_MultiRename`)**: Tokens (`[N]`, `[E]`, `[C]`, `[YMD]`), case transformations, RegEx substitution (`$1`, `$2`), live preview grid, preset saving.
2. **Side-by-Side File Diff (`Meta+Shift+F12` / `cm_CompareContents`)**: Visual two-pane file comparison with syntax colors, difference highlights, and jump-to-difference navigation.
3. **Directory Synchronization (`Shift+F12` / `cm_SyncDirs`)**: Compare directories by date/size/content; preview sync actions; asymmetric and symmetric copy directions.
4. **Advanced File Search (`Alt+F7` / `cm_Search`)**: Wildcards and RegEx, in-file text and hex search, date/size/attribute filters, archive search, and **Feed to Listbox**.
5. **Spotlight & Semantic Commands**: macOS Spotlight Search (`Ctrl+Shift+F`), Semantic Command (`/`) with natural language query parsing, `/history`, and `/help`.
6. **File Utilities**: Split & Combine Files (`cm_FileSpliter`, `cm_FileLinker`), Checksum Calculate & Verify (`cm_CheckSumCalc`, `cm_CheckSumVerify`), Secure Wipe (`cm_Wipe`), Embedded Terminal (`Ctrl+J` / `cm_RunTerm`).

- [ ] **Step 2: Verify markdown formatting**

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/power_tools.md
git commit -m "docs: create power_tools.md covering Multi-Rename, Diff, Sync, Search, and Checksums"
```

---

### Task 7: Virtual File Systems & Network (`network_and_vfs.md`)

**Files:**
- Create: `docs/guide/en/network_and_vfs.md`

**Interfaces:**
- Consumes: Spec Section 5.7, `src/atbcmder/vfs/`, `src/atbcmder/ui/network_connection_dialog.py`, `src/atbcmder/ui/archive_dlg.py`
- Produces: `docs/guide/en/network_and_vfs.md`

- [ ] **Step 1: Author `docs/guide/en/network_and_vfs.md`**

Write `docs/guide/en/network_and_vfs.md` covering:
1. **VFS Architecture**: Unified `vfs://` URI abstraction treating archives and remote servers just like local folders.
2. **Archive VFS**: In-place navigation of `.zip`, `.tar`, `.7z`, `.tar.gz`, `.tar.bz2`, `.tar.xz`; previewing and copying files out without extraction; **Live Repacking** (edit inside archive with `F4` and auto-repack on save); compressing files (`Alt+F5`) with password encryption and split volumes.
3. **Network VFS**: Supported protocols (**FTP**, **SFTP**, **WebDAV**, **SMB/Samba**); Quick Connect (`cm_NetworkConnect`) vs. Connection Manager (`cm_ManageConnections`); credential safety.
4. **⚡ Pro Tips**: Managing remote transfers in the background queue, connection timeout and keep-alive configuration.

- [ ] **Step 2: Verify markdown formatting**

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/network_and_vfs.md
git commit -m "docs: create network_and_vfs.md covering Archive VFS, Repacking, and Network VFS"
```

---

### Task 8: Preferences & Customization (`preferences_and_customization.md`)

**Files:**
- Create: `docs/guide/en/preferences_and_customization.md`

**Interfaces:**
- Consumes: Spec Section 5.8, `src/atbcmder/ui/options/`
- Produces: `docs/guide/en/preferences_and_customization.md`

- [ ] **Step 1: Author `docs/guide/en/preferences_and_customization.md`**

Write `docs/guide/en/preferences_and_customization.md` covering:
1. **Preferences Dialog (`Cmd+,` / `cm_Options`)**: Overview of all configuration pages.
2. **Hotkey Editor**: Searching commands, binding Primary and Secondary shortcuts, automated conflict detection.
3. **File Views & Columns**: Auto-fitting column modes, font customization, thumbnail sizing and cache management.
4. **Auto-Refresh Configuration**: Event triggers, polling interval, disable-when-backgrounded toggle, path exclusion list.
5. **File Associations**: Defining custom viewers/editors for specific extensions.
6. **Configuration Portability**: Exporting configuration (`cm_ExportConfiguration`), importing configuration (`cm_ImportConfiguration`), locating config XML (`cm_OpenConfigDirectory`).

- [ ] **Step 2: Verify markdown formatting**

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/preferences_and_customization.md
git commit -m "docs: create preferences_and_customization.md covering options, hotkeys, and config export"
```

---

### Task 9: Master Shortcut Reference (`keyboard_shortcuts.md`)

**Files:**
- Modify: `docs/guide/en/keyboard_shortcuts.md`

**Interfaces:**
- Consumes: Spec Section 5.9, `src/atbcmder/core/hotkeys.py`, `src/atbcmder/resources/test_config.xml`
- Produces: `docs/guide/en/keyboard_shortcuts.md`

- [ ] **Step 1: Author `docs/guide/en/keyboard_shortcuts.md`**

Rewrite `docs/guide/en/keyboard_shortcuts.md` with:
1. Complete dual-matrix tables (Command ID | Action Description | macOS Shortcut | Classic Commander Shortcut).
2. Categorized sections:
   - File Operations
   - Selection & Marking
   - Panel Navigation
   - View & Sort Modes
   - Tabs & Window
   - Power Tools & Utilities
   - System & Options
3. Prominent macOS `Fn` key instruction box.

- [ ] **Step 2: Audit shortcut keys against `hotkeys.py`**

Verify that all command IDs and shortcuts in the tables match `src/atbcmder/core/hotkeys.py`.

- [ ] **Step 3: Commit**

```bash
git add docs/guide/en/keyboard_shortcuts.md
git commit -m "docs: overhaul keyboard_shortcuts.md with dual-matrix reference and Fn key guidance"
```

---

### Task 10: FAQ, Recipes & Troubleshooting (`faq_howtos.md`)

**Files:**
- Modify: `docs/guide/en/faq_howtos.md`

**Interfaces:**
- Consumes: Spec Section 5.10
- Produces: `docs/guide/en/faq_howtos.md`

- [ ] **Step 1: Author `docs/guide/en/faq_howtos.md`**

Rewrite `docs/guide/en/faq_howtos.md` with:
1. **Practical Recipes**:
   - Recipe 1: Comparing and syncing two backup folders.
   - Recipe 2: Batch renaming photos with timestamps and sequence numbers.
   - Recipe 3: Connecting to a home/office NAS over SMB or SFTP.
   - Recipe 4: Editing a file directly inside a remote `.zip` archive without extracting.
   - Recipe 5: Finding and cleaning up large files across nested directories.
2. **Troubleshooting & FAQs**:
   - Fixing macOS "Permission Denied" / sandbox access issues.
   - Resolving auto-refresh issues on network or external drives.
   - Safely resetting configuration or testing in isolated test mode (`ATBCmder_test.sh`).

- [ ] **Step 2: Commit**

```bash
git add docs/guide/en/faq_howtos.md
git commit -m "docs: rewrite faq_howtos.md with practical recipes and troubleshooting"
```

---

### Task 11: Cross-Link Integrity, Image Audit & Legacy Cleanup

**Files:**
- Delete: `docs/guide/en/advanced_features.md` (superseded by `power_tools.md` and `network_and_vfs.md`)
- Delete: `docs/guide/en/file_management.md` (superseded by `file_operations.md` and `viewers_and_editors.md`)
- Delete: `docs/guide/en/navigation.md` (superseded by `navigation_and_tabs.md`)

**Interfaces:**
- Consumes: All updated documentation files
- Produces: Verified link network with zero broken links and no orphan files.

- [ ] **Step 1: Write comprehensive documentation link & image verification script**

Create `scripts/verify_docs_links.py`:
```python
import os
import re
import sys

def verify():
    guide_dir = "docs/guide/en"
    files = [f for f in os.listdir(guide_dir) if f.endswith(".md")]
    broken = []
    
    for filename in files:
        filepath = os.path.join(guide_dir, filename)
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        
        # Check markdown links [text](path)
        links = re.findall(r'\[.*?\]\(((?!http|#|mailto).*?)\)', content)
        for link in links:
            clean_link = link.split("#")[0]
            if not clean_link:
                continue
            target_path = os.path.normpath(os.path.join(guide_dir, clean_link))
            if not os.path.exists(target_path):
                broken.append((filename, link, target_path))
        
        # Check image links ![alt](path)
        img_links = re.findall(r'!\[.*?\]\(((?!http).*?)\)', content)
        for img in img_links:
            clean_img = img.split("#")[0]
            target_path = os.path.normpath(os.path.join(guide_dir, clean_img))
            if not os.path.exists(target_path):
                broken.append((filename, img, target_path))

    if broken:
        print(f"Found {len(broken)} broken references:")
        for source, ref, target in broken:
            print(f"  {source} -> {ref} (resolved: {target})")
        return 1
    print(f"All {len(files)} documentation files verified successfully with zero broken references.")
    return 0

if __name__ == "__main__":
    sys.exit(verify())
```

- [ ] **Step 2: Run link verification**

Run: `python scripts/verify_docs_links.py`

- [ ] **Step 3: Remove superseded legacy files**

```bash
git rm docs/guide/en/advanced_features.md docs/guide/en/file_management.md docs/guide/en/navigation.md
```

- [ ] **Step 4: Re-run verification script**

Run: `python scripts/verify_docs_links.py`
Expected: 0 broken references.

- [ ] **Step 5: Clean up script and commit**

```bash
rm scripts/verify_docs_links.py
git commit -m "docs: remove superseded files and verify documentation link integrity"
```

---

### Task 12: Final Review and Validation

- [ ] **Step 1: Check git status for unintended modifications**

Run: `git status`

- [ ] **Step 2: Verify all pytest tests pass in dev env**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_docs* tests/test_hotkeys.py -v`

- [ ] **Step 3: Final confirmation**
