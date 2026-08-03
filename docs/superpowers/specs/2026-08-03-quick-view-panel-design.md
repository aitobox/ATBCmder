# Quick View Panel Design Specification

## Overview

The Quick View Panel (`cm_QuickView`, triggered via `Ctrl+Q`) allows users to preview files in the opposite file panel as they navigate through files in the active panel. If the file type is supported by ATBCmder's universal viewer (text, media, images, PDF, CSV/JSON, docx), it displays a direct inline preview. If the file format is unsupported, a binary file, or a directory, the Quick View Panel displays a detailed file properties widget (file size, timestamps, UNIX permissions matrix, hashes, or directory entry stats).

Additionally, when Quick View is active and the user switches focus to the opposite panel (via `Tab` or mouse click), Quick View smoothly flips symmetrically so the newly inactive panel becomes the Quick View previewer for the newly active browsing panel.

## Key Requirements

1. **Hotkey & Command**: Register `cm_QuickView` mapped to `Ctrl+Q` (or `Cmd+Q` / `Ctrl+Q` on macOS), toggling Quick View mode on/off.
2. **Opposite Panel Target**: Activating Quick View turns the *opposite* panel into a Quick View container.
3. **Multi-Format Preview**:
   - Supported preview types (text, source code, media, images, PDF, structured data) embedded inline.
   - Fallback to `QuickViewPropertiesWidget` for unsupported binary formats or directories.
4. **Live Selection Updates**: As the cursor moves in the active panel, the opposite Quick View Panel updates dynamically (with 100ms debounce to ensure fluid keyboard navigation).
5. **Symmetric Flip**: Switching active panel focus while Quick View is open automatically moves Quick View to the opposite side, keeping the preview synchronized with the new active browsing panel.
6. **Internationalization (i18n)**: All UI labels and tooltips fully support tr() and dynamic language switching.

## Architecture & Module Structure

### 1. `src/atbcmder/ui/quick_view_panel.py` [NEW]

Contains two main classes:

#### `QuickViewContainer(QWidget)`
- Hosts a `QStackedWidget`:
  - `Index 0`: **Universal Viewer Stack Widget** — hosts panels derived from `universal_viewer` (`TextPanel`, `MediaPanel`, `PdfPanel`, `DataPanel`, `DocumentPanel`, `ImageViewer`).
  - `Index 1`: **Properties Widget** — `QuickViewPropertiesWidget`.
- Methods:
  - `load_file(filepath: str, entry: FileEntry | None = None) -> None`: Detects file type. If supported by viewer, loads into index 0 panel; otherwise loads into index 1 properties widget.
  - `clear() -> None`: Clears preview resources and resets view.
  - `cleanup() -> None`: Stops audio/video playback and releases temporary resources.

#### `QuickViewPropertiesWidget(QWidget)`
- Custom metadata & properties display widget for unsupported binary files and directories.
- Sections:
  - **Header**: File icon, filename, file format/MIME description, full path.
  - **Metadata Form**: File size (formatted & exact bytes), creation time, modification time, access time.
  - **UNIX Permissions**: Octal mode (e.g. `0755`) + Owner/Group/Others checkbox matrix.
  - **Asynchronous Stats/Hashes**:
    - For files: Background computation of MD5 & SHA256 hashes.
    - For directories: Directory items & subfolder count.

### 2. `src/atbcmder/ui/file_panel.py` [MODIFY]

- Wrap `FilePanel`'s main viewport area inside a `QStackedWidget`:
  - `Index 0`: `FileTableView` (normal file list view).
  - `Index 1`: `QuickViewContainer` (lazily instantiated when Quick View is toggled on).
- Add methods:
  - `set_quick_view_mode(enabled: bool) -> None`
  - `is_quick_view_active() -> bool`
  - `update_quick_view(entry: FileEntry)`

### 3. `src/atbcmder/ui/main_window.py` [MODIFY]

- Add `cm_QuickView` action and command binding (`Ctrl+Q`).
- Maintain `_quick_view_active` state across panels.
- Connect `selectionModel().currentChanged` of active panel to update opposite Quick View panel.
- Implement Symmetric Flip logic in `_set_active_panel(panel)`:
  - If Quick View is active when active panel changes, disable Quick View on the new active panel and enable it on the new opposite panel.

## Verification Plan

### Automated Tests
- Run pytest suite to ensure no regressions in file panel or command registry:
  ```bash
  PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/
  ```
- Write unit tests for `QuickViewContainer` and `QuickViewPropertiesWidget` in `tests/test_quick_view.py`.

### Manual Verification
- Test `Ctrl+Q` toggling on left and right panels.
- Test previewing text files, python scripts, images, audio, pdf, csv, and unknown binary files.
- Test previewing folders/directories.
- Test moving selection with arrow keys in active panel and observing instant updates on the opposite Quick View panel.
- Test pressing `Tab` to switch focus and verifying the Symmetric Flip behavior.
