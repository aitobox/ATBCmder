<!-- Source: docs/superpowers/plans/2026-07-11-hotkeys-complete-integration.md -->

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


---

<!-- Source: docs/superpowers/specs/2026-07-11-hotkeys-complete-design.md -->

# Hotkeys Complete Integration Design

## Background

The previous session (f4901860) completed an initial round of hotkey gap filling and settings panel enhancement, which has been merged to `master`. This spec covers the second pass: deeper alignment with the Pascal original (`shortcuts.scf`), adding missing dialog contexts (Editor/Differ/FindFiles/MultiRename), and implementing dynamic menu shortcut display.

## Goals

1. **Complete hotkey defaults** — Align `_DEFAULTS["hotkeys"]` in `config.py` with the Pascal `shortcuts.scf` (all missing bindings, corrected wrong bindings).
2. **Add new hotkey contexts** — Support `Editor`, `Differ`, `FindFiles`, `MultiRename` contexts in `hotkeys.py` and the settings panel.
3. **Settings panel enhancements** — Show all contexts including new ones, add shortcut conflict detection in the edit dialog.
4. **Dynamic menu shortcut display** — Build a `cmd_name → [QAction]` mapping in `MainWindow`, call `action.setShortcut()` after hotkeys are loaded or saved.

---

## Scope

### What is IN scope

- `src/atbcmder/core/config.py`: `_DEFAULTS["hotkeys"]` dictionary
- `src/atbcmder/core/hotkeys.py`: `HotkeyManager._bindings` initialization to include new contexts
- `src/atbcmder/ui/options/page_hotkeys.py`: settings panel context list + conflict detection dialog
- `src/atbcmder/ui/main_window.py`: menu construction refactor + `_cmd_actions` mapping + `_sync_menu_shortcuts()`

### What is OUT of scope

- Implementing the actual functionality behind the new commands (e.g., `cm_TransferLeft` logic)
- Adding new contexts to the file panel's `keyPressEvent` handler (stub/dispatch only)
- UI themes or layout changes

---

## Detailed Requirements

### R1: Hotkey Defaults — Main Context

Missing from current `_DEFAULTS["hotkeys"]["Main"]` (compared to Pascal `shortcuts.scf`):

| Key | Command |
|-----|---------|
| `F9` | `cm_RunTerm` |
| `Alt+F8` | `cm_ShowCmdLineHistory` |
| `Ctrl+Down` | `cm_ShowCmdLineHistory` |
| `Ctrl+Enter` | `cm_AddFilenameToCmdLine` |
| `Ctrl+PgDn` | `cm_OpenArchive` |
| `Ctrl+PgUp` | `cm_ChangeDirToParent` |
| `Ctrl+Alt+Enter` | `cm_ShellExecute` |
| `Ctrl+Shift+Enter` | `cm_AddPathAndFilenameToCmdLine` |
| `Ctrl+Shift+F7` | `cm_AddNewSearch` |
| `Ctrl+.` | `cm_ShowSysFiles` |
| `Shift+Tab` | `cm_FocusTreeView` |
| `Alt+Shift+F9` | `cm_TestArchive` |

**Corrections** (wrong values in current defaults):
- `Alt+F9`: was `cm_MultiRename`, should be `cm_ExtractFiles`

### R2: Hotkey Defaults — FilePanel Context

**Corrections:**
- `Ctrl+Left`: was `cm_TargetEqualSource`, should be `cm_TransferLeft`
- `Ctrl+Right`: was `cm_TargetEqualSource`, should be `cm_TransferRight`

**Missing:**
| Key | Command |
|-----|---------|
| `Ctrl+C` | `cm_CopyToClipboard` |
| `Ctrl+V` | `cm_PasteFromClipboard` |
| `Ctrl+X` | `cm_CutToClipboard` |

### R3: Hotkey Defaults — Editor Context (currently empty)

| Key | Command |
|-----|---------|
| `F7` | `cm_EditFind` |
| `F2` | `cm_FileSave` |
| `F3` | `cm_EditFindNext` |
| `Shift+F3` | `cm_EditFindPrevious` |
| `Ctrl+X` | `cm_EditCut` |
| `Ctrl+C` | `cm_EditCopy` |
| `Ctrl+Z` | `cm_EditUndo` |
| `Ctrl+V` | `cm_EditPaste` |
| `Ctrl+A` | `cm_EditSelectAll` |
| `Ctrl+Shift+Z` | `cm_EditRedo` |
| `Esc` | `cm_FileExit` |
| `Alt+X` | `cm_FileExit` |

### R4: New Context — Differ

| Key | Command |
|-----|---------|
| `F7` | `cm_Find` |
| `F3` | `cm_FindNext` |
| `Shift+F3` | `cm_FindPrev` |
| `Alt+Down` | `cm_NextDifference` |
| `Alt+Up` | `cm_PrevDifference` |
| `Alt+Home` | `cm_FirstDifference` |
| `Alt+End` | `cm_LastDifference` |
| `Alt+Left` | `cm_CopyRightToLeft` |
| `Alt+Right` | `cm_CopyLeftToRight` |
| `Alt+X` | `cm_Exit` |
| `Ctrl+R` | `cm_Reload` |

### R5: New Context — FindFiles

| Key | Command |
|-----|---------|
| `F3` | `cm_View` |
| `F4` | `cm_Edit` |
| `F9` | `cm_Start` |
| `Esc` | `cm_CancelClose` |
| `Ctrl+N` | `cm_NewSearch` |
| `Ctrl+Shift+N` | `cm_NewSearchClearFilters` |
| `Ctrl+L` | `cm_LastSearch` |

### R6: New Context — MultiRename

| Key | Command |
|-----|---------|
| `Ctrl+R` | `cm_ResetAll` |
| `Ctrl+I` | `cm_InvokeEditor` |
| `F3` | `cm_LoadNamesFromFile` |

### R7: Settings Panel — New Contexts

The `context_combo` in `page_hotkeys.py` should include all 7 contexts:
`Main`, `FilePanel`, `Viewer`, `Editor`, `Differ`, `FindFiles`, `MultiRename`

### R8: Settings Panel — Conflict Detection

When adding/editing a hotkey in `HotkeyEditDialog`, after the user confirms:
- Check if the same key is already used in the **same context**
- If conflict found, show a `QMessageBox.warning()` with:
  - Conflicting key
  - Current command it's bound to
  - Option to "Replace" or "Cancel"

### R9: Dynamic Menu Shortcut Display

In `MainWindow._init_menu()`:
1. Build `self._cmd_actions: dict[str, list[QAction]] = {}` mapping command names to their menu QActions.
2. Strip hardcoded shortcut text from action labels (e.g., `"View (F3)"` → `"View"`).
3. Add a new method `_sync_menu_shortcuts()` that iterates `_cmd_actions` and calls `action.setShortcut(QKeySequence(first_key))` based on current `HotkeyManager` bindings.
4. Call `_sync_menu_shortcuts()` at the end of `_init_menu()`.
5. In `page_hotkeys.save_settings()`, after saving to config, call `self.window()._sync_menu_shortcuts()` if the parent window is a `MainWindow`.

---

## Architecture

### Data Flow for Dynamic Menu Shortcuts

```
HotkeyManager._bindings["Main"][key] = cmd
    ↓
MainWindow._cmd_actions[cmd] = [QAction, ...]
    ↓
_sync_menu_shortcuts():
    for cmd, actions in _cmd_actions.items():
        keys = [k for k,v in Main bindings if v == cmd]
        first_key = keys[0] if keys else ""
        for action in actions:
            action.setShortcut(QKeySequence(first_key))
```

The `keyPressEvent` on `MainWindow` still handles the actual key dispatch — `setShortcut()` on QAction is used only for the visual hint shown in the menu.

---

## Files to Modify

| File | Changes |
|------|---------|
| `src/atbcmder/core/config.py` | Add missing keys to `_DEFAULTS["hotkeys"]`; add new context dicts (Differ, FindFiles, MultiRename) |
| `src/atbcmder/core/hotkeys.py` | Add new contexts to `_bindings` init in `__new__` and `_load()` |
| `src/atbcmder/ui/options/page_hotkeys.py` | Update context_combo items; add conflict detection in `HotkeyEditDialog` |
| `src/atbcmder/ui/main_window.py` | Build `_cmd_actions` dict; strip hardcoded shortcuts from labels; add `_sync_menu_shortcuts()` |

## Testing Strategy

- `src/atbcmder/tests/test_hotkeys.py` (existing): add tests for new contexts, verify bindings
- `src/atbcmder/tests/test_main_window_menu.py` (new or existing): verify `_cmd_actions` keys, verify `_sync_menu_shortcuts()` updates actions
- Manual: Open settings → Hotkeys, switch to Editor context, verify populated; change a binding, save, reopen menu → verify shortcut shown

---

## Spec Self-Review

1. **Placeholder scan**: No TBD/TODO found.
2. **Internal consistency**: `_cmd_actions` is set in `_init_menu()` before `_sync_menu_shortcuts()` is called. Settings panel `save_settings()` calls via `self.window()` which correctly reaches `MainWindow`.
3. **Scope check**: 4 tasks, each independently testable.
4. **Ambiguity**: Conflict detection is per-context only (not cross-context) — consistent with how Pascal handled it.


---

<!-- Source: docs/superpowers/specs/2026-07-14-secondary-shortcut-design.md -->

# Secondary Shortcut Key Design

## Overview
The goal of this feature is to allow ATBCmder to support up to two shortcut keys (a Primary and a Secondary shortcut) for a single command. The Hotkeys preference page will be updated to display commands as rows instead of shortcuts, enabling users to clearly see and assign two shortcut keys per command.

## Data Layer (`core/hotkeys.py`)
- **Compatibility**: The underlying mapping (`_bindings[context][key] = command`) remains exactly the same to guarantee 100% backward compatibility with Double Commander's original XML format. In the `atbcmder.xml` file, multiple shortcuts will simply appear as multiple keys mapping to the same command string.
- **Retrieval**: `keys_for_command(command, context)` will rely on the insertion order of Python dictionaries to differentiate the Primary and Secondary keys. The first returned key is the primary, the second is the secondary.
- **Constraints**: A maximum of 2 keys per command is officially supported by the UI. Setting a third key will either replace the secondary key or require removing one first.

## UI Layer (`ui/options/page_hotkeys.py`)
- **Table Structure**: The columns will be restructured to: `Command | Description | Primary Shortcut | Secondary Shortcut`.
- **Data Source**: Instead of iterating solely over bound shortcuts, the table will iterate over all available commands (from `CommandRegistry`). This allows users to easily assign shortcuts to commands that do not currently have any bindings.
- **Context Filtering**: The Context combo box (Main, FilePanel, etc.) remains. When switching contexts, the table will refresh the Primary/Secondary columns for that specific context.
- **Search Filtering**: The existing text filter will match against Command ID, Description, Primary Shortcut, and Secondary Shortcut.

## Interaction & Editing (`HotkeyEditDialog`)
- Double-clicking a command row or clicking "Edit" will open a redesigned `HotkeyEditDialog`.
- The dialog will fix the `Command` (read-only for the user since they selected the row) and display two input fields (`QKeySequenceEdit`): one for the **Primary Shortcut** and one for the **Secondary Shortcut**.
- Clearing an input field and saving will unbind the respective shortcut.
- Overwrite conflict detection will still be present to warn the user if a chosen shortcut is already assigned to another command.


---

