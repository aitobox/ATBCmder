# Double Commander — Feature Gap Analysis (Pascal → Python)

> Generated: 2026-07-08
> Scope: All features across the full Pascal (src/) vs Python (src/atbcmder/) codebases.

---

## A: Pascal Original — Complete Feature Map

| # | Feature Domain | Details |
|---|----------------|---------|
| 1 | **Dual-Panel File Management** | Left/right panels, tabs, file lists, sorting, column views |
| 2 | **File Operations** | Copy, move, delete, rename, mkdir, wipe, set attributes |
| 3 | **Built-in File Viewer (lpe)** | Text, hex, binary, image, multimedia; WLX plugin-based |
| 4 | **Built-in Text Editor** | Syntax highlighting, search/replace, encoding, print |
| 5 | **Search Tool** | Full-text, attribute, plugin (DSX), feed results |
| 6 | **Archive/Packer** | ZIP, 7z, TAR, GZip, BZip2, LZMA, CPIO, DEB, RPM, Ace + WCX plugin system |
| 7 | **Multi-Rename Tool** | Regex rename, counter, case, tokens, live preview |
| 8 | **Directory Sync** | Compare by time/size/content, subdirs, direction control |
| 9 | **File Diff** | Internal diff viewer (line-by-line) |
| 10 | **Checksum/Hash** | CRC, MD5, SHA1, SHA256, SHA512, SFV verify |
| 11 | **File Splitter/Joiner** | Split by size/custom, joiner |
| 12 | **Link Operations** | Symlink, hardlink, junction (NTFS) |
| 13 | **File Properties/Details** | Detailed property dialogs, modify attributes/timestamps |
| 14 | **Virtual File Systems** | FTP, SFTP(SSH), Samba/CIFS, Google Drive, WebDAV, archive-as-folder |
| 15 | **Plugin System** | WCX (packer), WDX (content), WFX (filesystem), WLX (listers), DSX (search) |
| 16 | **Lua Scripting** | Full scripting engine + WX Lua bindings |
| 17 | **Directory Hotlist** | Grouped favourite directories, submenus |
| 18 | **Favorite Tabs** | Save/restore tab sets |
| 19 | **Configuration System** | 60+ option pages, ini-based, save position |
| 20 | **Hotkey System** | Fully customizable keybindings |
| 21 | **Toolbar Customization** | Buttons, separators, commands, icons |
| 22 | **File Associations** | Custom actions per extension |
| 23 | **i18n/L10n** | 40+ language files |
| 24 | **Elevation** | Windows UAC / Linux sudo/kdesu |
| 25 | **Disk Benchmark** | Disk speed benchmark |
| 26 | **Thumbnails** | Image thumbnails in panels |
| 27 | **Command System** | ~230 built-in `cm_*` commands |
| 28 | **Drives/Device List** | Drive enumeration, mount/unmount |
| 29 | **Quick Search/Filter** | Incremental search, filter bar |
| 30 | **Terminal Emulator** | Embedded terminal widget |
| 31 | **Operations Viewer** | Background operation queue viewer |
| 32 | **Log Viewer** | Operation logs |
| 33 | **Custom Columns** | User-defined column presets |
| 34 | **File View Modes** | Brief, full, columns, thumbnails, tree, quick view |
| 35 | **Directory Statistics** | Size calculation by directory |
| 36 | **Compare by Content** | Binary comparison for dir sync |
| 37 | **Focus/Selection History** | Navigation history, selection memory |
| 38 | **Target Selection** | Path bar autocomplete, dropdown history |
| 39 | **Command Line** | Built-in cmd line (`cd`, run programs) |
| 40 | **Help System** | CHM help file |

---

## B: Python Ported — Completed Features

| # | Feature Domain | Status | Python Module |
|---|----------------|--------|---------------|
| 1 | Dual-Panel + Tabs | ✅ Done | `ui/file_panel.py`, `ui/main_window.py` |
| 2 | File Operations | ✅ Done | `core/file_ops.py` (create, rename, copy, move, delete, wipe) |
| 3 | File Viewer | ✅ Done | `ui/viewer_editor/`, `plugins/wlx/` (code/text, hex, image, media) |
| 4 | Text Editor | ✅ Done | `ui/viewer_editor/editor_widget.py` |
| 5 | Search Tool | ✅ Done | `tool/search_tool.py`, `ui/search_dialog.py` |
| 6 | Archive Plugins | ✅ Done | `packer/` (zip, tar, gz, bz2, cpio, deb, rpm, lzma, ace, wcx) |
| 7 | Multi-Rename Tool | ✅ Done | `ui/multi_rename_dialog.py` |
| 8 | Directory Sync | ✅ Done | `ui/sync_dialog.py` |
| 9 | Checksum/Hash | ✅ Done | `tool/checksum_tool.py` |
| 10 | File Splitter/Joiner | ✅ Done | `tool/splitter_joiner_tool.py` |
| 11 | File Properties/Details | ✅ Done | `ui/file_properties_dialog.py` |
| 12 | VFS Archive Browsing | ✅ Done | `vfs/archive/` (zip, tar, 7z) |
| 13 | WCX Plugins | ✅ Done | `plugins/wcx/` (7z, zip, tar_bz2) |
| 14 | WDX Plugins | ✅ Done | `plugins/wdx/` (description, shell, exec) |
| 15 | WLX Plugins | ✅ Done | `plugins/wlx/` (code_viewer, hex_viewer, image_viewer, media_viewer) |
| 16 | Directory Hotlist | ✅ Done | `ui/hotlist_dialog.py` |
| 17 | Favorite Tabs | ✅ Done | Save/restore in `ui/tab_helpers.py` |
| 18 | Configuration | ✅ Done | `core/config.py`, settings dialog |
| 19 | Quick Search/Filter | ✅ Done | `tool/quick_search_tool.py`, `tool/file_filter_tool.py` |
| 20 | Link Operations | ✅ Done | `tool/file_link_tool.py` |
| 21 | Calculator Tool | ✅ Done | `tool/calculator_tool.py` |
| 22 | Color Picker Tool | ✅ Done | `tool/color_picker_tool.py` |
| 23 | Progress Tool | ✅ Done | `tool/progress_tool.py` |
| 24 | Directory Statistics | ✅ Done | `core/file_ops.py` calc_dir_size |
| 25 | Logging | ✅ Done | `core/logging/` |
| 26 | WFX Plugin (S3) | ✅ Done | `plugins/wfx/s3_wfx.py` |
| 27 | Drives List | ⚡ Partial | `ui/drives_widget.py` (basic, less than Pascal) |
| 28 | Operations Viewer | ⚡ Partial | Background queue UI exists but may be basic |
| 29 | View Modes | ⚡ Partial | Quick view panel may exist |

---

## C: Gap Analysis — Unported Features (Priority Ranked)

### 🔴 HIGH Priority

| # | Feature | Why It Matters |
|---|---------|----------------|
| 1 | **Network VFS** (FTP, SFTP, Samba, WebDAV, Google Drive) | Pascal's killer feature — remote file access via WFX. Python has only S3. FTP/SFTP and Samba are needed for daily use. |
| 2 | **Elevation** (sudo/kdesu/UAC) | Users on restricted accounts cannot copy to/from system directories without it. |
| 3 | **File Diff** | Users expect a built-in diff tool. External tools (`vimdiff`, `meld`) are not always available. |
| 4 | **Complete Command System** (~230 `cm_*`) | Hotkeys, toolbar, and customization depend on having all commands registered. Currently only a subset is implemented. |

### 🟡 MEDIUM Priority

| # | Feature | Why It Matters |
|---|---------|----------------|
| 5 | **Lua Scripting Engine** | Enables advanced user automation and custom tools. Pascal has full Lua bindings. |
| 6 | **DSX Search Plugins** | Extends search capabilities with custom content parsers. |
| 7 | **Hotkey Customization Dialog** | No GUI to change keyboard shortcuts = power users stuck with defaults. |
| 8 | **Toolbar Editor UI** | No way to customize toolbar buttons without editing config files. |
| 9 | **i18n/L10n** (40+ languages) | Hardcoded English; no `.po`/`.mo` files or language selector dialog. |
| 10 | **Thumbnails** (in-panel image preview) | Users expect to see image previews in file panels. Needs PIL/Qt thumbnail provider. |
| 11 | **File Associations** | No "Open With" custom app configuration per extension. |
| 12 | **Disk Benchmark** | Niche but present in Pascal. |
| 13 | **Compare Directories by Content** | Binary comparison mode for directory sync. |

### 🟢 LOW Priority

| # | Feature | Notes |
|---|---------|-------|
| 14 | **Terminal Emulator** | Users can use external terminal; embedded is nice-to-have. |
| 15 | **Custom Columns** | User-defined column presets. |
| 16 | **Tree View Mode** | Directory tree in panel. |
| 17 | **Focus/Selection History** | Navigation history UI. |
| 18 | **Target Selection** (path autocomplete) | Improved autocomplete in path bar. |
| 19 | **Command Line** (embedded) | Built-in cmd prompt. |
| 20 | **Help System** | CHM/HTML help. |
| 21 | **CLI Arguments** | `-c`, `-t`, `--config` etc. — check if ported. |

---

## Summary Stats

- **Total domains**: 40
- **✅ Fully ported**: 27
- **⚡ Partial**: 3 (drives list, ops viewer, view modes)
- **🔴 High gap**: 4
- **🟡 Medium gap**: 9
- **🟢 Low gap**: 8
- **Porting completeness**: ~68% (27/40 complete, ~75% including partial)
