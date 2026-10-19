# Specification: Issue #67 Reset Selection on Panel Path Change

## 1. Background & Problem Statement
In ATBCmder, when a file panel changes directory (via entering child directory, going up to parent, breadcrumb navigation, address bar, drive switching, or history back/forward navigation), `FileSystemModel` and `NavigationHistory` previously retained and restored selections per directory path.
This violates standard dual-panel file manager conventions (Double Commander, Total Commander), and presents a high-risk user experience where navigating back into a previously visited folder silently re-selects previously selected items, leading to unintended batch file operations (delete, copy, move).

## 2. Requirements & Expected Behavior
1. **Selection Reset on Path Navigation**:
   Whenever a panel navigates to a different directory (including child directory, parent directory, path input, breadcrumb, history back/forward), `FileSystemModel._selected` must be completely reset to empty (`set()`), and `selection_changed.emit(0, total)` must be emitted.
2. **No Automatic Selection Persistence Across Navigation**:
   `NavigationHistory` must not automatically save or restore selection sets during path changes or `push`/`back`/`forward`. Entering a directory always starts with 0 selected items.
3. **Cursor Focus Preservation**:
   Cursor positioning (active row and focused entry name) across navigation and history (`save_cursor` / `get_cursor` / `cursor_restored`) must remain intact.
4. **Manual Selection Clipboard Preserved**:
   Manual `save_selection()` and `restore_selection()` (e.g. Mark -> Save/Restore Selection) remain functional and must not be overwritten by navigation history.
5. **In-Directory Refresh Preservation**:
   Refreshing the current directory (manual `refresh()` or background directory watcher updates) must continue to preserve current selections within that same directory.

## 3. Technical Design

### A. `src/atbcmder/core/fs_model.py`
- In `navigate_to`:
  - When pushing history, do not pass selection names (`selection=None`).
- In `history_back()` and `history_forward()`:
  - Remove calls to `_nav_history.save_selection(...)`.
  - Remove `saved = self._nav_history.get_selection(...)` and `self._saved_selection = saved` (which previously corrupted the manual selection clipboard).
- In `_on_isdir_result`:
  - Reset `self._selected.clear()`.
  - Record that a path change navigation is underway (`self._is_path_navigation = True`).
- In `_on_loaded`:
  - If `self._is_path_navigation` is True (or if path changed):
    `selected_names = set()` (no files selected, no history selection restored).
    Reset `self._is_path_navigation = False`.
  - If it is a refresh of the current directory (`not self._is_path_navigation` and `path == self._path`):
    `selected_names` keeps currently selected entry names in the directory.
- In `deselect_all()`:
  - Clean up redundant `_nav_history.save_selection(self._path, set())`.

### B. `src/atbcmder/core/navigation_history.py`
- In `push(path, selection=None, cursor=None)`:
  - Deprecate automatic selection caching during push. If `selection` is passed, do not cache it automatically, or make selection memory strictly opt-in/standalone.
  - Maintain `save_selection(path, selection)` and `get_selection(path)` methods for backward compatibility, but ensure navigation history does not auto-save or auto-restore them.

### C. Test Coverage
- Add comprehensive test cases in `tests/test_panel_path_change_reset_selection.py` validating:
  - Direct directory navigation (`navigate_to`) resets selection to empty.
  - Parent directory navigation (`navigate_parent`) resets selection to empty.
  - `history_back()` and `history_forward()` reset selection to empty, while preserving cursor position.
  - Manual `save_selection()` and `restore_selection()` work independently.
  - Manual `refresh()` on the same directory preserves selected files.
  - Full existing test suite runs without regression.
