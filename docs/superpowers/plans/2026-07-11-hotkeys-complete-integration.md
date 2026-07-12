# Hotkeys Complete Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align default hotkeys with doublecmd original config, support editor/dialog contexts, improve hotkeys page UI with conflict checks, and dynamically show shortcuts in main menu items.

**Architecture:** Update central `config.py` default settings, update `hotkeys.py` singleton to register new contexts, add conflict warnings in `page_hotkeys.py`, and refactor `MainWindow._init_menu` to strip static shortcuts and build a dynamically refreshed shortcut map.

**Tech Stack:** Python 3.12+, PySide6 (Qt6)

## Global Constraints
- Do not introduce external dependencies.
- Retain all type hints and docstrings.
- Ensure all tests pass.

---

### Task 1: Complete default hotkey mappings in configuration

**Files:**
- Modify: `src/atbcmder/core/config.py:72-200`
- Test: `src/atbcmder/tests/test_config.py`

**Interfaces:**
- Consumes: `_DEFAULTS`
- Produces: Updated `_DEFAULTS` dict with missing hotkeys and new context dictionaries.

- [ ] **Step 1: Write a failing test for new defaults**
  Create or edit a test in `src/atbcmder/tests/test_config.py` that asserts the new hotkeys (e.g. `Ctrl+PgDn` -> `cm_OpenArchive` in `Main`, and the existence of the `Editor`, `Differ`, `FindFiles`, and `MultiRename` contexts).
  ```python
  def test_new_hotkey_defaults():
      from atbcmder.core.config import _DEFAULTS
      hotkeys = _DEFAULTS["hotkeys"]
      assert hotkeys["Main"]["Ctrl+PgDn"] == "cm_OpenArchive"
      assert "Editor" in hotkeys
      assert hotkeys["Editor"]["F2"] == "cm_FileSave"
      assert "Differ" in hotkeys
      assert "FindFiles" in hotkeys
      assert "MultiRename" in hotkeys
  ```
- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONPATH=. pytest src/atbcmder/tests/test_config.py::test_new_hotkey_defaults -v`
  Expected: FAIL (assertion error or KeyError)
- [ ] **Step 3: Modify `src/atbcmder/core/config.py` to add new keys**
  Update `_DEFAULTS` in `src/atbcmder/core/config.py` to update the hotkey structure:
  ```python
  # In _DEFAULTS:
  "hotkeys": {
      "Main": {
          # Keep existing, add/fix:
          "F9": "cm_RunTerm",
          "Alt+F8": "cm_ShowCmdLineHistory",
          "Ctrl+Down": "cm_ShowCmdLineHistory",
          "Ctrl+Enter": "cm_AddFilenameToCmdLine",
          "Ctrl+PgDn": "cm_OpenArchive",
          "Ctrl+PgUp": "cm_ChangeDirToParent",
          "Ctrl+Alt+Enter": "cm_ShellExecute",
          "Ctrl+Shift+Enter": "cm_AddPathAndFilenameToCmdLine",
          "Ctrl+Shift+F7": "cm_AddNewSearch",
          "Ctrl+.": "cm_ShowSysFiles",
          "Shift+Tab": "cm_FocusTreeView",
          "Alt+Shift+F9": "cm_TestArchive",
          "Alt+F9": "cm_ExtractFiles", # Corrected from cm_MultiRename
          # (other existing hotkeys...)
      },
      "FilePanel": {
          # Keep existing, add/fix:
          "Ctrl+Left": "cm_TransferLeft",
          "Ctrl+Right": "cm_TransferRight",
          "Ctrl+C": "cm_CopyToClipboard",
          "Ctrl+V": "cm_PasteFromClipboard",
          "Ctrl+X": "cm_CutToClipboard",
          # (other existing hotkeys...)
      },
      "Viewer": {
          # (existing viewer hotkeys...)
      },
      "Editor": {
          "F7": "cm_EditFind",
          "F2": "cm_FileSave",
          "F3": "cm_EditFindNext",
          "Shift+F3": "cm_EditFindPrevious",
          "Ctrl+X": "cm_EditCut",
          "Ctrl+C": "cm_EditCopy",
          "Ctrl+Z": "cm_EditUndo",
          "Ctrl+V": "cm_EditPaste",
          "Ctrl+A": "cm_EditSelectAll",
          "Ctrl+Shift+Z": "cm_EditRedo",
          "Esc": "cm_FileExit",
          "Alt+X": "cm_FileExit",
      },
      "Differ": {
          "F7": "cm_Find",
          "F3": "cm_FindNext",
          "Shift+F3": "cm_FindPrev",
          "Alt+Down": "cm_NextDifference",
          "Alt+Up": "cm_PrevDifference",
          "Alt+Home": "cm_FirstDifference",
          "Alt+End": "cm_LastDifference",
          "Alt+Left": "cm_CopyRightToLeft",
          "Alt+Right": "cm_CopyLeftToRight",
          "Alt+X": "cm_Exit",
          "Ctrl+R": "cm_Reload",
      },
      "FindFiles": {
          "F3": "cm_View",
          "F4": "cm_Edit",
          "F9": "cm_Start",
          "Esc": "cm_CancelClose",
          "Ctrl+N": "cm_NewSearch",
          "Ctrl+Shift+N": "cm_NewSearchClearFilters",
          "Ctrl+L": "cm_LastSearch",
      },
      "MultiRename": {
          "Ctrl+R": "cm_ResetAll",
          "Ctrl+I": "cm_InvokeEditor",
          "F3": "cm_LoadNamesFromFile",
      }
  }
  ```
- [ ] **Step 4: Run test to verify it passes**
  Run: `PYTHONPATH=. pytest src/atbcmder/tests/test_config.py::test_new_hotkey_defaults -v`
  Expected: PASS
- [ ] **Step 5: Commit**
  ```bash
  git add src/atbcmder/core/config.py src/atbcmder/tests/test_config.py
  git commit -m "feat: complete doublecmd hotkey defaults and add new contexts in config"
  ```

---

### Task 2: Register new hotkey contexts in HotkeyManager

**Files:**
- Modify: `src/atbcmder/core/hotkeys.py`
- Test: `src/atbcmder/tests/test_hotkeys.py`

**Interfaces:**
- Consumes: HotkeyManager singleton structure
- Produces: Updated singleton `self._bindings` covering all 7 contexts.

- [ ] **Step 1: Write a failing test for contexts in HotkeyManager**
  Verify HotkeyManager loads all 7 contexts.
  ```python
  def test_hotkey_manager_contexts():
      from atbcmder.core.hotkeys import HotkeyManager
      mgr = HotkeyManager()
      for ctx in ["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]:
          assert ctx in mgr._bindings
  ```
- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONPATH=. pytest src/atbcmder/tests/test_hotkeys.py::test_hotkey_manager_contexts -v`
  Expected: FAIL (KeyError for "Differ" etc.)
- [ ] **Step 3: Modify `src/atbcmder/core/hotkeys.py`**
  Modify the list of contexts initialized in `__new__` and reset in `_load` to:
  `["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]`
- [ ] **Step 4: Run test to verify it passes**
  Run: `PYTHONPATH=. pytest src/atbcmder/tests/test_hotkeys.py::test_hotkey_manager_contexts -v`
  Expected: PASS
- [ ] **Step 5: Commit**
  ```bash
  git add src/atbcmder/core/hotkeys.py src/atbcmder/tests/test_hotkeys.py
  git commit -m "feat: register new hotkey contexts in HotkeyManager"
  ```

---

### Task 3: Support new contexts and add conflict checks in Settings page

**Files:**
- Modify: `src/atbcmder/ui/options/page_hotkeys.py`
- Test: `src/atbcmder/tests/test_page_hotkeys.py` (create if not exists)

**Interfaces:**
- Consumes: Settings page controls, `HotkeyEditDialog` inputs.
- Produces: Conflict warnings popup, dynamically updated local settings.

- [ ] **Step 1: Write a test for context options and save/load**
  Verify page lists all contexts and does not crash when showing/saving them.
- [ ] **Step 2: Modify page_hotkeys.py to update context list**
  Change context combo item list to:
  `["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]`
  Make sure `load_settings` loops through this list as well.
- [ ] **Step 3: Add conflict checking to edit/add flows**
  In `HotkeyEditDialog` or `HotkeysPage._on_add` / `_on_edit`, check if the key sequence is already assigned in that context. If so, prompt the user with a `QMessageBox` asking if they want to override.
- [ ] **Step 4: Run unit/integration tests to verify Hotkeys page**
  Verify no syntax errors and save works correctly.
- [ ] **Step 5: Commit**
  ```bash
  git add src/atbcmder/ui/options/page_hotkeys.py
  git commit -m "feat: update hotkeys page contexts list and add shortcut conflict checks"
  ```

---

### Task 4: Dynamic menu shortcuts mapping and sync

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/ui/options/page_hotkeys.py` (save callback)
- Test: `src/atbcmder/tests/test_menu_shortcuts.py` (new test file)

**Interfaces:**
- Consumes: `MainWindow` menu actions, `HotkeyManager` Main context bindings
- Produces: Dynamically set shortcut key bindings and clean menu text descriptors on QActions.

- [ ] **Step 1: Write tests for menu shortcut syncing**
  Verify menu action shortcuts sync correctly when `_sync_menu_shortcuts()` is called.
- [ ] **Step 2: Clean menu action texts and map them**
  In `MainWindow._init_menu()`, clean labels like `tr("View (F3)")` to `tr("View")`.
  Build `self._cmd_actions: dict[str, list[QAction]]` mapping commands to their QAction objects (e.g. `"cm_View"` -> `[act_view]`).
- [ ] **Step 3: Implement `_sync_menu_shortcuts`**
  ```python
  def _sync_menu_shortcuts(self) -> None:
      from atbcmder.core.hotkeys import HotkeyManager
      mgr = HotkeyManager()
      for cmd, actions in self._cmd_actions.items():
          keys = mgr.keys_for_command(cmd, "Main")
          shortcut = QKeySequence(keys[0]) if keys else QKeySequence()
          for action in actions:
              action.setShortcut(shortcut)
  ```
  Call this at the end of `_init_menu()`.
- [ ] **Step 4: Call sync on settings save**
  In `HotkeysPage.save_settings()`, find the main window parent and invoke `_sync_menu_shortcuts()` to dynamically update.
- [ ] **Step 5: Run tests and commit**
  Run: `PYTHONPATH=. pytest src/atbcmder/tests/` to verify all tests pass.
  ```bash
  git add src/atbcmder/ui/main_window.py src/atbcmder/ui/options/page_hotkeys.py
  git commit -m "feat: dynamically show/sync main menu shortcuts from HotkeyManager"
  ```
