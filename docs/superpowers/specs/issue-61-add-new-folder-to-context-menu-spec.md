# Specification: Issue #61 — Add "New Folder" to File Panel Context Menu

## 1. Problem Statement & Motivation
Currently in ATBCmder's dual-panel file manager:
1. When right-clicking a file or directory item (foreground menu, `background=False`), the context menu contains operations like Open, Open With, Pack, Move, Copy, Rename, Delete, Cut/Copy/Paste, Properties, etc., but lacks a direct "New Folder" action. A user looking at files who wants to create a new folder must rely on the `F7` shortcut key or click the function bar at the bottom.
2. When right-clicking in blank area (background menu, `background=True`), "Folder" is nested under the `New -> Folder` secondary submenu, which adds extra mouse travel and clicks.
3. In `FilePanel._create_context_menu` (the standalone/fallback context menu when `MainWindow` is not used), neither foreground nor background menus have a "New Folder" option.

To improve file organization efficiency and align with modern desktop file manager conventions (such as macOS Finder, Windows Explorer, and Double Commander), "New Folder" must be directly available in the right-click context menu with shortcut indicator `F7` and bound to `cmd_MakeDir`.

## 2. Requirements & Scope

### 2.1 Main Window Context Menu (`src/atbcmder/ui/main_window.py`)
- **Foreground Context Menu (`background=False`)**:
  - Add `act_mkdir = QAction(tr("New Folder"), self)`.
  - Set shortcut: `act_mkdir.setShortcut(QKeySequence("F7"))`.
  - Connect triggered signal: `act_mkdir.triggered.connect(self.cmd_MakeDir)`.
  - Placement: Place in the file operations section (adjacent to Move, Copy, Rename, Delete) with clear logical grouping.
- **Background Context Menu (`background=True`)**:
  - Add top-level action `act_mkdir = QAction(tr("New Folder"), self)` with shortcut `F7` connecting to `self.cmd_MakeDir`.
  - Keep the existing `New -> Folder (F7)` and `New -> File (Shift+F4)` submenu for backwards compatibility and consistency.
- **Panel Focus Synchronization**:
  - In `show_context_menu(self, pos, panel=None, background=False, ...)`:
    Ensure `if panel and panel != self.active_panel: self._set_active_panel(panel)` so that invoking `cmd_MakeDir` creates the folder in the panel that was clicked.

### 2.2 FilePanel Fallback Context Menu (`src/atbcmder/ui/file_panel.py`)
- **Fallback Action**:
  - Implement `FilePanel.cmd_MakeDir()`:
    - If `self.window()` has `cmd_MakeDir` and `self.window() != self`, delegate to `self.window().cmd_MakeDir()`.
    - Otherwise, provide standalone fallback implementation using `QInputDialog.getText(self, tr("Create Directory"), tr("Enter folder name:"))` and `make_directory()`.
- **`_create_context_menu`**:
  - In foreground menu (`background=False`): add `New Folder` (`tr("New Folder")`) with shortcut `F7` connected to `self.cmd_MakeDir`.
  - In background menu (`background=True`): add `New Folder` (`tr("New Folder")`) with shortcut `F7` connected to `self.cmd_MakeDir`.

### 2.3 Internationalization (i18n)
- Use `tr("New Folder")` for all newly added UI action items.
- Ensure `New Folder` is defined in `scripts/glossary_data.py` with accurate and idiomatic translations across languages:
  - `zh_CN`: `新建文件夹`
  - `zh_TW`: `新建資料夾`
  - `ja`: `新規フォルダー`
  - `de`: `Neuer Ordner`
  - `fr`: `Nouveau dossier`
  - `es`: `Nueva carpeta`
  - `ru`: `Новая папка`
  - `ko`: `새 폴더`
- Extract strings to `atbcmder.pot` with 0 warnings, sync all 31 language catalogs, and compile `.mo` files.

### 2.4 Testing & Verification
- Add unit tests in `tests/test_file_panel.py` and `tests/test_main_window.py`:
  - Test foreground context menu contains "New Folder" action with shortcut `F7`.
  - Test background context menu contains top-level "New Folder" action with shortcut `F7`.
  - Test `FilePanel._create_context_menu` contains "New Folder" action in both foreground and background modes.
  - Test clicking "New Folder" invokes `cmd_MakeDir`.
- Verify full test suite passes with 0 regressions.
