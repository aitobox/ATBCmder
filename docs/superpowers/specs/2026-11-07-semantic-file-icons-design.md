# Design: Semantic File Type Icons for File Panel

**Date:** 2026-11-07  
**Status:** Draft / Pending Approval  
**Topic:** File panel semantic vector icon classification with ultra-low memory overhead  

---

## 1. Intent & Why

In ATBCmder's current file table panel, all files with extensions display a generic, blank white-sheet icon. This happens because `_icon_for_entry()` calls `QFileIconProvider.icon(QFileInfo(f"dummy.{ext}"))`, which on macOS cannot resolve uncreated dummy files and always falls back to the system's root blank document icon.

The objective is to display distinct, aesthetically unified semantic icons (e.g., zip archive icon, audio music icon, video player icon, code icon, spreadsheet icon, etc.) in the file panel, while keeping memory overhead at an absolute minimum and maintaining zero-lag UI scrolling even in folders containing 100,000+ files.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Intuitive Visual Hierarchy**: Users can immediately identify file categories (archive, media, code, office documents) at a glance without reading extensions.
- **Aesthetic Consistency**: Use ATBCmder's existing Lucide minimalist vector icons, rendered crisply at 16×16 and Retina (@2x/@3x), seamlessly adapting to macOS light and dark themes.
- **Ultra-low Memory Footprint**: Entire application shares ~10–12 singleton `QIcon` objects for all file entries (<50 KB total RAM overhead regardless of directory size).
- **Zero-lag Resolution**: O(1) in-memory dictionary lookup by extension; 0 disk I/O, 0 filesystem stat calls, 0 IPC/system API blocking during row painting.
- **Dynamic Theme Switch**: Automatically re-render tinted vector icons when macOS switches between light and dark modes.

### Non-Goals
- Content-based file sniffing (e.g., reading magic bytes from disk), which would cause disk I/O latency.
- Extracting native 3rd-party application icons (e.g., proprietary app logos), which would break visual uniformity and consume significant memory.

### Anti-Goals
- Allocating separate `QIcon` or `QPixmap` instances per row or per file item.

---

## 3. Approaches Considered & Selected

| Approach | Description | Trade-offs | Decision |
| :--- | :--- | :--- | :--- |
| **1. Static Extension Hash Map + Lucide Vector Singleton Cache** | Comprehensive static extension map to semantic categories; ~12 shared `QIcon` singletons. | Fixed extension list in code; ultra-low RAM (<50 KB), microsecond O(1) lookup, zero I/O, perfectly matches current UI style. | **Selected (User Confirmed)** |
| **2. XML-Configurable Mapping System** | Store extension-to-icon rules in XML config, editable by users. | Flexible, but adds XML parsing, validation, and schema complexity for little practical benefit on standard file types. | Rejected |
| **3. Dynamic MIME Type Sniffing** | Use Python `mimetypes.guess_type()`. | Poor support for modern dev formats (`.ts`, `.rs`, `.zst`, `.dmg`), requiring extensive fallbacks and slower execution. | Rejected |

---

## 4. Semantic Categories & Icon Mapping

| Category | File Extensions | Lucide SVG Asset |
| :--- | :--- | :--- |
| **Archive / Compressed** | `zip`, `7z`, `rar`, `tar`, `gz`, `tgz`, `bz2`, `tbz2`, `xz`, `txz`, `zst`, `iso`, `dmg`, `pkg`, `deb`, `rpm`, `apk`, `jar`, `whl` | `package-x-generic.svg` |
| **Audio** | `mp3`, `wav`, `flac`, `aac`, `ogg`, `m4a`, `wma`, `opus`, `ape`, `aiff`, `alac`, `mid`, `midi` | `panel-audio.svg` |
| **Video** | `mp4`, `mkv`, `avi`, `mov`, `wmv`, `flv`, `webm`, `m4v`, `ts`, `rmvb`, `3gp`, `vob` | `panel-video.svg` |
| **Image** | `png`, `jpg`, `jpeg`, `gif`, `webp`, `bmp`, `svg`, `ico`, `tiff`, `tif`, `heic`, `raw`, `psd`, `ai` | `panel-image.svg` |
| **Code / Developer** | `py`, `c`, `cpp`, `h`, `hpp`, `pas`, `rs`, `go`, `java`, `js`, `ts`, `jsx`, `tsx`, `html`, `css`, `scss`, `less`, `json`, `yaml`, `yml`, `toml`, `xml`, `sql`, `sh`, `bash`, `zsh`, `fish`, `diff`, `patch` | `panel-code.svg` |
| **Document / Text** | `txt`, `md`, `markdown`, `rst`, `log`, `pdf`, `doc`, `docx`, `rtf`, `tex` | `document-edit.svg` |
| **Spreadsheet** | `xls`, `xlsx`, `csv`, `tsv`, `ods` | `panel-spreadsheet.svg` |
| **Presentation** | `ppt`, `pptx`, `key`, `odp` | `panel-presentation.svg` |
| **Executable / Binary** | `exe`, `app`, `bin`, `dll`, `so`, `dylib`, `bat`, `cmd` | `utilities-terminal.svg` |
| **Default / Unknown** | Any unmatched extension or regular extensionless file | `document-preview.svg` |
| **Directory / Folder** | Directories | Retain system folder icon / `folder-new.svg` |

---

## 5. Technical Architecture

### 5.1 Modules Affected
- **`src/atbcmder/core/fs_icons.py`**:
  - Add `_EXT_TO_CATEGORY: dict[str, str]` mapping lowercased extensions to category names.
  - Add `_CATEGORY_TO_ICON_NAME: dict[str, str]` mapping categories to Lucide asset names.
  - Add `_category_icon_cache: dict[str, QIcon]` for caching singletons rendered at 16×16 (and Retina scales).
  - Update `_icon_for_entry(entry: FileEntry) -> QIcon`:
    1. Check `entry.is_dir` -> folder icon.
    2. Check `entry.ext.lower()` against `_EXT_TO_CATEGORY` -> return cached category `QIcon`.
    3. If extensionless or unmatched: check executable permissions / path cache or return default document icon (`document-preview`).
  - Update `_icon_cache_clear()`: clear `_category_icon_cache` alongside `_type_icon_cache` and `_path_icon_cache`.

### 5.2 Theme Adaptability
- In `atbcmder.ui.utils.lucide_icon(name, size=16)`: already utilizes `_is_dark_mode()` and `_render_svg_icon()` with Apple HIG light (`#1C1C1E`) and dark (`#EBEBF0`) tints.
- When `main_window.py` detects OS theme switch or `invalidate_icon_cache()` is called, `_icon_cache_clear()` flushes `_category_icon_cache`, causing the next paint to cleanly re-render icons in the new palette.

---

## 6. Verification & Test Plan

1. **Unit Tests**:
   - Verify `_icon_for_entry` returns valid non-null `QIcon` objects for various extensions (`.zip`, `.mp3`, `.mp4`, `.py`, `.xlsx`, `.md`, etc.).
   - Verify that different categories return distinct icons (`icon_zip != icon_mp3`).
   - Verify that multiple files of the same category share the exact same `QIcon` object instance (singleton verification).
   - Verify `_icon_cache_clear()` properly invalidates the category cache.
2. **Regression Testing**:
   - Run `pytest tests/test_fs_model_split.py` and `tests/codereview/20261107_040000/test_panel_performance.py`.
   - Ensure existing tests pass without regressions.
3. **Performance & Memory Verification**:
   - Confirm scrolling through large lists (1,000+ files) exhibits 0 FPS drop and unmeasurable memory variation.
