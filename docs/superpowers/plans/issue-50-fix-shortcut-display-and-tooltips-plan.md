# Implementation Plan: Fix Missing Menu Shortcuts and Mismatched Toolbar Tooltips

- **Issue**: [#50](https://github.com/aitobox/ATBCmder/issues/50)
- **Spec**: `docs/superpowers/specs/issue-50-fix-shortcut-display-and-tooltips-spec.md`
- **Branch**: `agent/issue-50-fix-shortcut-display-and-tooltips`

---

## Task Breakdown & Execution Steps

### Task 1: Fix `HotkeyManager._normalize_key` for Numpad Symbols
- **File**: `src/atbcmder/core/hotkeys.py`
- **Changes**:
  - Update `_normalize_key`:
    - `.replace("Num+", "+")`
    - `.replace("Num-", "-")`
    - `.replace("Num*", "*")`
    - `.replace("Num/", "/")`
- **Verification**:
  - `python -c "from atbcmder.core.hotkeys import HotkeyManager; assert HotkeyManager._normalize_key('Num*') == '*'; assert HotkeyManager._normalize_key('Shift+Num+') == 'Shift++'"`

### Task 2: Update `CMD_ALIASES` in `main_window.py`
- **File**: `src/atbcmder/ui/main_window.py`
- **Changes**:
  - Add missing aliases to `CMD_ALIASES`:
    - `"cm_HorizontalPanels": "cm_HorizontalFilePanels"`
    - `"cm_FileProperties": "cm_SetFileProperties"`
    - `"cm_Rename": "cm_RenameOnly"`
    - `"cm_CheckForUpdate": "cm_CheckForUpdates"`
- **Verification**:
  - Inspect `CMD_ALIASES` dictionary lookup.

### Task 3: Update `MainWindow._sync_menu_shortcuts`
- **File**: `src/atbcmder/ui/main_window.py`
- **Changes**:
  - Separate toolbar actions from menu actions using `action.property("is_toolbar_action")`.
  - For toolbar actions: clear `action.setShortcuts([])`.
  - For menu actions: if `qkeys` is non-empty, call `action.setShortcuts(qkeys)` for all menu actions in `valid_actions`.
  - If `qkeys` is empty, do not wipe already-assigned shortcuts from a previous alias.
- **Verification**:
  - Verify that both `commands_menu` and `show_menu` instances of `cm_FlatView` have `Ctrl+B`.
  - Verify that `show_menu`'s `cm_HorizontalFilePanels` has `Ctrl+Shift+H`.

### Task 4: Fix Static Tooltip Definitions in `tooltip_registry.py`
- **File**: `src/atbcmder/ui/tooltip_registry.py`
- **Changes**:
  - Update `_build_definitions()`:
    - `cm_BriefView`: `shortcut="⌘F1 / Ctrl+F1"`
    - `cm_ColumnsView`: `shortcut="⌘F2 / Ctrl+F2"`
    - `cm_ThumbnailsView`: `shortcut="⇧⌘F1 / Ctrl+Shift+F1"`
    - `cm_FlatView`: `shortcut="⌘B / Ctrl+B"`
    - `cm_ChangeDirToHome`: `shortcut="⇧⌘Home / Ctrl+Shift+Home"`
    - `cm_TargetEqualSource`: `shortcut="⌘← / Ctrl+Left"`
    - `cm_CompareDirs`: `shortcut=""`
    - `cm_Rename`: `shortcut="F2 / Shift+F6"`
  - Add aliases to `ALIASES`:
    - `"cm_FileProperties": "cm_SetFileProperties"`
    - `"cm_Rename": "cm_RenameOnly"`
    - `"cm_CompareDirs": "cm_CompareDirectories"`
    - `"cm_HorizontalPanels": "cm_HorizontalFilePanels"`

### Task 5: Dynamic `HotkeyManager` Shortcut Resolution in `get_tooltip_data`
- **File**: `src/atbcmder/ui/tooltip_registry.py`
- **Changes**:
  - In `get_tooltip_data()`, if the key or canonical key starts with `"cm_"`, query `HotkeyManager` for the active shortcut.
  - If found, format via `format_badge_shortcut(keys[0])` and override `data.shortcut`.
- **Verification**:
  - Run `tests/test_tooltip_registry.py`.

### Task 6: Unit and Integration Tests
- **Files**:
  - Create `tests/test_menu_shortcuts.py` checking all menu item shortcuts for `cm_FlatView`, `cm_HorizontalFilePanels`, `cm_MarkInvert`, `cm_MarkPlus`, `cm_MarkMinus`, `cm_MarkCurrentExtension`, `cm_SaveFavoriteTabs`.
  - Update `tests/test_tooltip_registry.py` to assert the corrected tooltip shortcuts for view modes, home directory, and target equal source.
- **Verification**:
  - Run `PYTHONPATH=src pytest tests/test_menu_shortcuts.py tests/test_tooltip_registry.py tests/test_toolbars_rich_tooltip.py -v`.

### Task 7: Full Test Suite Verification
- **Command**: `PYTHONPATH=src pytest tests/`
- **Expected Outcome**: All existing and new tests pass.

### Task 8: `grill-me` Audit & Review Handoff
- **Steps**:
  - Audit deliverables against acceptance criteria.
  - Set state to `reviewing`.
