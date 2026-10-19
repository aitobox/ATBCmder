# Implementation Plan: Issue #61 — Add "New Folder" to Context Menu

## Overview
Implement "New Folder" (`F7`) in both foreground (file selected) and background (empty area) right-click context menus in `MainWindow` and `FilePanel`, with full i18n support and automated tests.

---

### Task 1: Write Failing Unit Tests (TDD - RED)
- **Target Files**:
  - `tests/test_file_panel.py`
  - `tests/test_main_window.py`
- **Actions**:
  - Add test `test_file_panel_create_context_menu_has_new_folder` in `tests/test_file_panel.py` to check both `background=False` and `background=True` menus have an action with text "New Folder".
  - Add test `test_main_window_show_context_menu_has_new_folder` in `tests/test_main_window.py` to check foreground and background context menus created by `MainWindow.show_context_menu` contain a "New Folder" action with shortcut "F7" connected to `cmd_MakeDir`.
- **Command**:
  ```bash
  PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel.py tests/test_main_window.py -k "context_menu" -v
  ```
- **Expected Outcome**: Tests fail because "New Folder" is not yet added to these menus.

---

### Task 2: Implement "New Folder" in MainWindow Context Menu
- **Target File**: `src/atbcmder/ui/main_window.py`
- **Actions**:
  - In `show_context_menu(self, pos, panel=None, background=False, exec_menu=True)`:
    - Ensure panel focus activation: `if panel and panel != self.active_panel: self._set_active_panel(panel)`
    - In foreground menu (`not background`):
      - After delete or within file operations block, add:
        ```python
        act_mkdir = QAction(tr("New Folder"), self)
        act_mkdir.setShortcut(QKeySequence("F7"))
        act_mkdir.triggered.connect(self.cmd_MakeDir)
        menu.addAction(act_mkdir)
        ```
    - In background menu (`background=True`):
      - Add top-level action:
        ```python
        act_mkdir_bg = QAction(tr("New Folder"), self)
        act_mkdir_bg.setShortcut(QKeySequence("F7"))
        act_mkdir_bg.triggered.connect(self.cmd_MakeDir)
        menu.addAction(act_mkdir_bg)
        ```
        (placed directly in the top-level menu before or alongside `Paste`/`New`).

---

### Task 3: Implement Fallback & "New Folder" in FilePanel Context Menu
- **Target File**: `src/atbcmder/ui/file_panel.py`
- **Actions**:
  - Add `cmd_MakeDir(self) -> None` on `FilePanel`:
    - If `hasattr(self.window(), "cmd_MakeDir") and self.window() != self`, delegate to `self.window().cmd_MakeDir()`.
    - Otherwise, handle folder creation directly using `QInputDialog` and `make_directory()`.
  - In `_create_context_menu(self, background: bool = False, target_path: str | None = None) -> QMenu`:
    - In foreground menu (`not background`): add `tr("New Folder")` action with shortcut `F7` connected to `self.cmd_MakeDir`.
    - In background menu (`background=True`): add `tr("New Folder")` action with shortcut `F7` connected to `self.cmd_MakeDir`.

---

### Task 4: Verify Tests Pass (TDD - GREEN)
- **Command**:
  ```bash
  PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel.py tests/test_main_window.py -k "context_menu" -v
  ```
- **Expected Outcome**: All tests pass.

---

### Task 5: i18n & Translation Catalog Update
- **Target Files**:
  - `scripts/glossary_data.py`
  - `src/atbcmder/locale/atbcmder.pot`
  - `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po`
  - `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo`
- **Actions**:
  - Add curated translations for `"New Folder"` across all supported languages in `scripts/glossary_data.py`.
  - Extract strings: `PYTHONPATH=src conda run -n ATBCmder python -m scripts.extract_strings --source src/atbcmder --output src/atbcmder/locale/atbcmder.pot`.
  - Sync all translations: `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_all_translations`.
  - Compile `.mo` files: `PYTHONPATH=src conda run -n ATBCmder python scripts/compile_mo.py`.
  - Run i18n test suite: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_i18n*.py -v`.

---

### Task 6: Full Regression Verification
- **Command**:
  ```bash
  PYTHONPATH=src conda run -n ATBCmder pytest tests/
  ```
- **Expected Outcome**: Full suite passes with zero regressions.
