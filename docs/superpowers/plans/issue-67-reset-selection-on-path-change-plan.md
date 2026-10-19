# Implementation Plan: Issue #67 Reset Selection on Panel Path Change

## Overview
Remove automatic selection caching and restoration upon directory navigation in `FileSystemModel` and `NavigationHistory`, ensuring entering any directory always starts with an empty selection, while preserving cursor focus restoration and in-directory refresh selections.

---

### Task 1: Write Automated Reproduction Tests (TDD)
- **Target File**: `tests/test_panel_path_change_reset_selection.py`
- **Tests**:
  1. `test_path_navigation_clears_selection`: Navigating from `dir_a` (with selected files) to `dir_b` leaves `_selected` empty.
  2. `test_history_back_does_not_restore_selection`: Going back to `dir_a` after previously selecting files in `dir_a` leaves `_selected` empty.
  3. `test_history_back_preserves_cursor_focus`: Going back to `dir_a` properly restores cursor focus to the previously active row.
  4. `test_same_directory_refresh_preserves_selection`: Calling `refresh()` on the current directory preserves selected items.
  5. `test_manual_save_and_restore_selection_independent`: Manual `save_selection()` and `restore_selection()` work as intended and are not overridden by navigation.
- **Verification Command**:
  `PYTHONPATH=src /opt/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_panel_path_change_reset_selection.py`

---

### Task 2: Update `NavigationHistory`
- **Target File**: `src/atbcmder/core/navigation_history.py`
- **Changes**:
  - In `push(path, selection=None, cursor=None)`: Do not automatically cache selection into `_selection_cache`.
  - Retain `save_selection` and `get_selection` methods for backward compatibility, but remove auto-invocation during navigation push.

---

### Task 3: Update `FileSystemModel`
- **Target File**: `src/atbcmder/core/fs_model.py`
- **Changes**:
  - In `navigate_to`: Do not pass `self._selected_entry_names()` when calling `push()`.
  - In `_on_isdir_result`: Set `self._is_path_navigation = True` and clear `self._selected`.
  - In `history_back()` and `history_forward()`:
    - Remove calls to `_nav_history.save_selection(...)`.
    - Remove `self._saved_selection = self._nav_history.get_selection(...)`.
  - In `_on_loaded`:
    - When `self._is_path_navigation` is True (path changed):
      Do not restore any selection; keep `selected_names = set()`.
      Reset `self._is_path_navigation = False`.
    - When loading same directory (e.g. `refresh()`):
      Preserve current selection from existing entries.
  - In `deselect_all()`:
    - Remove `_nav_history.save_selection(...)`.

---

### Task 4: Verify Tests & Regression Check
- Run `tests/test_panel_path_change_reset_selection.py`.
- Run related tests: `tests/test_history_restore.py`, `tests/test_panel_focus_and_move_selection.py`, `tests/test_low_priority_modules.py`.
- Run full test suite.
