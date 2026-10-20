# Technical Specification: Issue #70 - Context Menu "New File" Entry

## 1. Overview & Objective
In ATBCmder's file panel right-click context menu, users currently have a top-level "New Folder" (新建文件夹) action, but "New File" (新建文件) is only present in a nested submenu ("New" -> "File") in the background menu, and missing entirely from the foreground (file-item) context menu.
This feature places "New File" directly beneath "New Folder" as a top-level action in both foreground and background context menus, wires it to the existing `cmd_EditNew` workflow with shortcut `Shift+F4`, removes duplicate submenu entries, ensures file creation is scoped to the triggering panel's current directory, and supports full i18n and fallback behavior in `FilePanel`.

## 2. Scope of Changes

### 2.1 `MainWindow.show_context_menu` (`src/atbcmder/ui/main_window.py`)
- **Foreground Menu (`background=False`)**:
  - Insert `act_newfile = QAction(tr("New File"), self)` immediately below `act_mkdir` ("New Folder").
  - Set shortcut to `QKeySequence("Shift+F4")`.
  - Connect to `self.cmd_EditNew`.
- **Background Menu (`background=True`)**:
  - Insert `act_newfile_bg = QAction(tr("New File"), self)` immediately below `act_mkdir_bg` ("New Folder").
  - Set shortcut to `QKeySequence("Shift+F4")`.
  - Connect to `self.cmd_EditNew`.
  - Remove redundant `new_menu = menu.addMenu(tr("New"))` and its children ("Folder", "File") to prevent duplicate entries.
- **Directory Scope**:
  - Context menu already binds to the active panel (`self._set_active_panel(panel)`), ensuring `cmd_EditNew` operates in the directory of the panel where right-click occurred, rather than any selected item path.

### 2.2 `FilePanel` (`src/atbcmder/ui/file_panel.py`)
- **`_create_context_menu`**:
  - In both foreground and background menus, add `act_newfile` ("New File", shortcut `Shift+F4`) directly beneath `act_mkdir` ("New Folder").
  - Connect `act_newfile.triggered` to `self.cmd_EditNew`.
- **`cmd_EditNew` Method**:
  - Implement `FilePanel.cmd_EditNew(self)`:
    - If `self.window()` has `cmd_EditNew` and `window != self`:
      - Set active panel if `hasattr(window, "_set_active_panel")`.
      - Delegate to `window.cmd_EditNew()`.
    - Fallback implementation (standalone widget / unit tests):
      - Prompt for filename using `QInputDialog.getText(self, tr("New File"), tr("Enter filename:"))`.
      - Validate input; abort if canceled or empty.
      - Prevent silent collision if directory exists.
      - If file does not exist, create it empty, refresh model, and call `model.request_focus(filename)`.

### 2.3 `MainWindow.cmd_EditNew` Hardening
- Strip whitespace from entered filename.
- Validate that if entered path points to an existing directory, display an error message.
- Call `model.request_focus(filename)` upon file creation so the new file is immediately selected and visible in the file panel.

### 2.4 Internationalization & Localization
- Use `tr()` for all UI strings: "New File", "Enter filename:", "A directory with that name already exists.".
- Ensure Chinese translations map correctly ("New File" -> "新建文件").

## 3. Edge Cases & Error Handling
1. **User cancels input dialog**: No file is created, no editor opened.
2. **Whitespace-only or empty filename**: Handled as cancellation; no error dialog needed.
3. **Directory with the same name exists**: Show warning/error dialog; do not attempt to open directory in file editor.
4. **File already exists**: Do NOT overwrite or truncate existing content; open the existing file in the editor.
5. **Permission denied or invalid path**: Catch `OSError` and show `QMessageBox.critical` with descriptive message.
6. **VFS paths (`vfs://`)**: Route to `_open_new_vfs_editor(filepath, filename)`.

## 4. Verification Plan
- Unit test coverage in `tests/test_file_panel.py`:
  - `test_file_panel_context_menu_has_new_file`: verify foreground & background menus in `_create_context_menu` contain "New File" below "New Folder", have shortcut `Shift+F4`, and trigger `cmd_EditNew`.
  - `test_main_window_context_menu_has_new_file`: verify foreground & background menus in `show_context_menu` contain top-level "New File" below "New Folder", have shortcut `Shift+F4`, trigger `cmd_EditNew`, and background menu has no duplicate "New" submenu.
  - `test_cmd_edit_new_behavior`: verify cancellation, existing dir error, and creation + request_focus.
- Full test suite run with zero regressions.
