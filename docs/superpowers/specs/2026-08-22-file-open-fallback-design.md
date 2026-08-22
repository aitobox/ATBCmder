# Smart File Open Dispatch & System Default Fallback Design

**Date:** 2026-08-22  
**Status:** Approved  
**Author:** Antigravity  

---

## 1. Overview & Goals

In ATBCmder, the built-in viewer (`UniversalViewerDialog`) supports various rich media and document formats including images, audio/video, PDF, EPUB, DOCX, JSON, and source code / text files. However, when users encounter unsupported file formats (such as disk images like `.dmg`, system packages like `.pkg`, proprietary document formats, and miscellaneous binary executables), opening the file previously forced a hexadecimal dump in `TextPanel`.

The goal of this feature is to provide an intuitive and efficient file activation experience:
1. **Double-Click / Enter (Activation)**: Intelligently dispatch files. Files supported by the internal viewer open in `UniversalViewerDialog` (or specialized media/image viewers); unsupported formats automatically open using the OS default application (via `QDesktopServices.openUrl`).
2. **F3 Key (Explicit View)**: Retain the dedicated viewer capability, allowing developers and power users to inspect raw binary bytes in Hex view when explicitly invoked, while adding a one-click shortcut to launch the system default application.

---

## 2. Multi-Layer File Type Detection Architecture (`is_viewer_supported`)

A centralized detector module `atbcmder.core.file_type_detector` will provide `is_viewer_supported(filepath: str) -> bool`. The detection runs through 5 sequential layers for maximum speed and accuracy:

```
+-------------------------------------------------------------+
|                     File Path Input                         |
+-------------------------------------------------------------+
                              |
                              v
   +-------------------------------------------------------+
   | Layer 1: Dedicated Viewer Panels                      |
   | (Image, Media, PDF, EPUB, DOCX, Data/JSON)            |
   +-------------------------------------------------------+
              | (Yes: Supported)            | (No)
              v                             v
       [ Return True ]     +---------------------------------------------------+
                           | Layer 2: Fast Binary / Executable Blacklist       |
                           | (.dmg, .pkg, .app, .exe, .iso, .pages, .xlsx ...) |
                           +---------------------------------------------------+
                                         | (Yes: Unsupported)    | (No)
                                         v                       v
                                  [ Return False ]  +------------------------------------+
                                                    | Layer 3: Known Text & Code Exts    |
                                                    | (.txt, .py, .md, .c, .js, .sh ...) |
                                                    +------------------------------------+
                                                              | (Yes: Supported)   | (No)
                                                              v                    v
                                                       [ Return True ]  +------------------------------------+
                                                                        | Layer 4: MIME Type Detection       |
                                                                        | (text/*, image/*, audio/*, video/*)|
                                                                        +------------------------------------+
                                                                                  | (Yes: Supported)   | (No)
                                                                                  v                    v
                                                                           [ Return True ]  +------------------------------------+
                                                                                            | Layer 5: 8KB Binary Sniffing       |
                                                                                            | (Check for \x00 & control bytes)   |
                                                                                            +------------------------------------+
                                                                                                      |                |
                                                                                           (Text / Clean)      (Null byte found)
                                                                                                      |                |
                                                                                                      v                v
                                                                                               [ Return True ]  [ Return False ]
```

### Layer Details

1. **Layer 1: Dedicated Viewer Panel Extensions**
   - **Images**: `ImagePanel.SUPPORTED_EXTENSIONS` (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.svg`, `.bmp`, `.ico`, `.tiff`, etc.)
   - **Audio/Video**: `MediaPanel.SUPPORTED_EXTENSIONS` (`.mp4`, `.mkv`, `.avi`, `.mov`, `.mp3`, `.flac`, `.wav`, `.aac`, etc.)
   - **PDF**: `PdfPanel.SUPPORTED_EXTENSIONS` (`.pdf`, conditional on `PySide6.QtPdfWidgets` availability)
   - **E-books**: `EpubPanel.SUPPORTED_EXTENSIONS` (`.epub`, `.mobi`, `.azw3`, `.fb2`, `.cbr`, `.cbz`)
   - **Documents & Structured Data**: `DocumentPanel.SUPPORTED_EXTENSIONS` (`.docx`, conditional on `docx` availability), `DataPanel.SUPPORTED_EXTENSIONS` (`.json`)
   - *Result*: Returns `True` if extension matches and runtime dependency is satisfied.

2. **Layer 2: Fast Binary / Executable Rejection List**
   - Explicit list of known binary, archive, package, and unsupported proprietary application formats:
     - OS packages & installers: `.dmg`, `.pkg`, `.app`, `.exe`, `.msi`, `.deb`, `.rpm`, `.apk`, `.ipa`
     - System libraries & object files: `.dylib`, `.so`, `.dll`, `.bin`, `.iso`, `.img`, `.o`, `.a`, `.lib`, `.class`, `.pyc`
     - Office / proprietary formats without built-in renderers: `.pages`, `.numbers`, `.key`, `.pptx`, `.ppt`, `.xlsx`, `.xls`, `.vsd`, `.sketch`, `.psd`, `.ai`, `.blend`
   - *Result*: Fast return of `False` without disk I/O.

3. **Layer 3: Known Text & Source Code Whitelist**
   - Comprehensive set of programming, markup, data serialization, and configuration extensions:
     - `.txt`, `.text`, `.md`, `.markdown`, `.rst`, `.log`, `.csv`, `.tsv`
     - `.py`, `.pyw`, `.c`, `.h`, `.cpp`, `.hpp`, `.cc`, `.cxx`, `.cs`, `.java`, `.kt`, `.kts`, `.swift`, `.go`, `.rs`, `.rb`, `.php`
     - `.js`, `.jsx`, `.mjs`, `.ts`, `.tsx`, `.vue`, `.svelte`, `.html`, `.htm`, `.css`, `.scss`, `.sass`, `.less`
     - `.json`, `.yaml`, `.yml`, `.toml`, `.ini`, `.cfg`, `.conf`, `.xml`, `.plist`, `.properties`, `.env`
     - `.sh`, `.bash`, `.zsh`, `.fish`, `.bat`, `.cmd`, `.ps1`, `.sql`, `.diff`, `.patch`, `.dockerfile`, `.cmake`, `.makefile`
   - *Result*: Returns `True` immediately.

4. **Layer 4: MIME Type Detection**
   - Uses `mimetypes.guess_type(filepath)`:
   - If MIME type starts with `text/`, `image/`, `audio/`, or `video/`, returns `True`.

5. **Layer 5: Safe Content Sniffing (Fallback for Unknown / No Extension)**
   - For files with unknown extensions or extensionless files (e.g., `Makefile`, `LICENSE`, `Brewfile`, `hosts`, `config`):
   - Reads the first 8,192 bytes (8KB).
   - If `b"\x00"` is present or >30% non-whitespace control characters (`0x00`-`0x08`, `0x0B`-`0x0C`, `0x0E`-`0x1F`) exist, classifies as binary (`False`).
   - Otherwise tests UTF-8 / system encoding decoding; on success returns `True`.

---

## 3. File Dispatching Workflows

### 3.1 Double-Click / Enter Activation (`_open_file`)

When an item in the file list is activated:

1. **VFS Handling**:
   - If `filepath` starts with `vfs://`:
     - Extract to a temporary file via `_open_vfs_file`.
     - Run `is_viewer_supported` on the extracted temporary file.
     - If supported, open in `UniversalViewerDialog`.
     - If unsupported, launch with `QDesktopServices.openUrl(QUrl.fromLocalFile(tmp_path))`.
2. **User File Associations**:
   - Query `AssociationManager`: if the user configured a custom action for the file pattern, execute the user's defined action.
3. **Internal Viewer vs System Open**:
   - If `is_viewer_supported(filepath)` is `True`:
     - If audio file: delegate to `cmd_View()` / `AudioPlayerDialog`.
     - If image file: open in `ImageViewerDialog`.
     - Otherwise: open in `UniversalViewerDialog`.
   - If `is_viewer_supported(filepath)` is `False`:
     - Log external launch via `write_log()`.
     - Execute `QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(filepath)))`.
     - If execution fails, notify the user on the status bar.

### 3.2 F3 View Command (`cmd_View`)

When `F3` or `cm_View` is explicitly invoked:
1. Keeps full access to `UniversalViewerDialog` (including Hex view for raw binaries).
2. Adds a toolbar and shortcut action: **"Open with System" (`Ctrl+O` / `Alt+O`)** in `UniversalViewerDialog` so users inspecting a binary file can quickly launch it in the default OS application with a single click.

---

## 4. Error Handling & Edge Cases

| Edge Case | Handling Strategy |
|-----------|-------------------|
| **Empty File (0 bytes)** | Layer 5 treats 0-byte files as valid text (openable in `TextPanel`). |
| **Special Characters / Spaces in Path** | Paths normalized with `os.path.abspath` and passed via `QUrl.fromLocalFile()`. |
| **Missing Optional Dependencies** | If `QtPdfWidgets` or `docx` is missing, `is_viewer_supported` returns `False`, smoothly falling back to system default. |
| **System Open Failure** | If `QDesktopServices.openUrl` returns `False`, display warning in status bar and offer fallback to Hex viewer. |
| **Large Unknown Files** | Sniffing is strictly capped at 8KB to ensure 0 UI latency. |
| **i18n** | All user messages and action labels use `tr()` with translations provided. |

---

## 5. Verification Plan

### Automated Tests
- Unit tests for `is_viewer_supported` across various extensions and file contents:
  - Known image/media/pdf/docx extensions.
  - Known binary extensions (`.dmg`, `.pkg`, `.app`, `.exe`, `.iso`, etc.).
  - Known code/text extensions (`.py`, `.txt`, `.md`, `.rs`, `.json`, etc.).
  - Extensionless text files (`LICENSE`, `Makefile`) vs extensionless binary files (compiled binaries with `\x00`).
  - Empty files and corrupted headers.
- Unit tests for `_open_file` dispatching:
  - Mocking `QDesktopServices.openUrl` to verify correct fallback for unsupported files.
  - Verifying `UniversalViewerDialog` is invoked for supported files.

### Manual Verification
- Double-clicking `.dmg` opens macOS DiskImageMounter / Finder.
- Double-clicking `.py`, `.txt`, `.png`, `.mp3` opens within ATBCmder's built-in viewers.
- Pressing `F3` on `.dmg` opens in `UniversalViewerDialog` (Hex mode) with "Open with System" action available in toolbar.
