# Implementation Plan: Issue #70 - Context Menu "New File" Entry

## Task 1: Write Unit Tests (TDD - Test First)
**Files**: `tests/test_file_panel.py`
**Actions**:
1. Add `test_file_panel_create_context_menu_has_new_file`:
   - Tests `panel._create_context_menu(background=False)`:
     - Verify "New File" action is present directly after "New Folder".
     - Verify shortcut is "Shift+F4".
     - Trigger action and assert `panel.cmd_EditNew` is invoked.
   - Tests `panel._create_context_menu(background=True)`:
     - Verify "New File" action is present directly after "New Folder".
     - Verify shortcut is "Shift+F4".
     - Trigger action and assert `panel.cmd_EditNew` is invoked.
2. Add `test_main_window_show_context_menu_has_new_file`:
   - Tests `win.show_context_menu(pos=None, panel=win.left_panel, background=False, exec_menu=False)`:
     - Verify "New File" action is present immediately following "New Folder".
     - Verify shortcut is "Shift+F4".
     - Trigger action and assert `win.cmd_EditNew` is invoked.
   - Tests `win.show_context_menu(pos=None, panel=win.left_panel, background=True, exec_menu=False)`:
     - Verify "New File" action is present immediately following "New Folder".
     - Verify shortcut is "Shift+F4".
     - Trigger action and assert `win.cmd_EditNew` is invoked.
     - Verify no duplicate "New" submenu or duplicate "New File" / "Folder" entries exist.
3. Add `test_cmd_edit_new_behavior`:
   - Test cancel input -> does not create file.
   - Test file creation -> creates file, refreshes model, requests focus, opens editor.
   - Test existing directory conflict -> shows warning/critical, does not open editor.

## Task 2: Implement FilePanel Context Menu & `cmd_EditNew`
**Files**: `src/atbcmder/ui/file_panel.py`
**Actions**:
1. Implement `cmd_EditNew(self) -> None`:
   - Checks `self.window()`. If window has `cmd_EditNew` and `window != self`:
     - call `window._set_active_panel(self)` if available.
     - call `window.cmd_EditNew()`.
   - Otherwise fallback: prompt for filename with `QInputDialog.getText`, validate, create empty file if not exists, refresh model, request focus.
2. Update `_create_context_menu`:
   - In foreground menu: add `act_newfile = menu.addAction(tr("New File"))`, set shortcut `Shift+F4`, connect to `self.cmd_EditNew`, immediately after `act_mkdir`.
   - In background menu: add `act_newfile = menu.addAction(tr("New File"))`, set shortcut `Shift+F4`, connect to `self.cmd_EditNew`, immediately after `act_mkdir`.

## Task 3: Implement MainWindow Context Menu & `cmd_EditNew` Updates
**Files**: `src/atbcmder/ui/main_window.py`
**Actions**:
1. In `MainWindow.show_context_menu`:
   - Foreground menu: after `act_mkdir` ("New Folder"), add `act_newfile` ("New File", shortcut `Shift+F4`, triggered `self.cmd_EditNew`).
   - Background menu: after `act_mkdir_bg` ("New Folder"), add `act_newfile_bg` ("New File", shortcut `Shift+F4`, triggered `self.cmd_EditNew`).
   - Remove redundant `new_menu = menu.addMenu(tr("New"))` and its inner actions.
2. In `MainWindow.cmd_EditNew`:
   - Strip whitespace from entered filename.
   - If target exists as directory, show critical error dialog.
   - If created file does not exist, create empty file, call `model.refresh()` and `model.request_focus(filename)`.
   - Open editor.

## Task 4: Internationalization (i18n) Verification & Catalog Update
**Files**: `src/atbcmder/locale/*`
**Actions**:
- Ensure all strings are wrapped in `tr()`.
- Verify `zh_CN` translation for "New File" ("新建文件"), "A directory with that name already exists." ("已存在同名目录。").
- Compile `.mo` if any `.po` is updated.

## Task 5: Verification & Regressions Check
**Command**:
`PYTHONPATH=src /Library/Frameworks/Python.framework/Versions/3.12/bin/pytest tests/test_file_panel.py tests/test_main_window.py`
and full test suite.
