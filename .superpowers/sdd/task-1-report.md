# Task 1 Report: Hotlist Configuration Core

## Implemented
Created the `HotlistConfig` singleton and default XML resource to separate the "Directory Hotlist" configuration from the main application configuration file (`atbcmder.xml`) into its dedicated file (`atbhotlist.xml`).

1. **`src/atbcmder/core/hotlist_config.py`**:
   - Implemented `HotlistConfig` singleton class managing `<config_dir>/atbhotlist.xml`.
   - Included `get()` and `set()` methods compatible with both `"hotlist"` prefixed calls (e.g. `cfg.get("hotlist", "items")`) and direct option calls (e.g. `cfg.get("items")`).
   - Implemented automatic migration for legacy `bookmarks` list and legacy `hotlist` dictionary stored in main `Config`.
   - Added `_reset_instance()` helper for clean singleton isolation across unit tests.

2. **`src/atbcmder/resources/default_hotlist.xml`**:
   - Created default UTF-8 XML configuration seeded with macOS default path items (`/Users` and `/Applications`) and hotlist settings (`add_target`, `full_expand`, `show_path_in_popup`, etc.).

3. **`tests/test_hotlist_config.py`**:
   - Implemented unit tests covering singleton behavior, default values, flexible get/set method variants, file persistence with reload, and legacy `bookmarks`/`hotlist` migration.

## TDD Evidence

### RED Phase
Command: `PYTHONPATH=src pytest tests/test_hotlist_config.py`
Output:
```text
ImportError while importing test module '/Users/brainzhang/.gemini/antigravity/worktrees/ATBCmder/refactor_favorite_tabs_config/tests/test_hotlist_config.py'.
...
E   ModuleNotFoundError: No module named 'atbcmder.core.hotlist_config'
```
*Reason for expected failure:* `HotlistConfig` class and module had not been created yet.

### GREEN Phase
Command: `PYTHONPATH=src pytest tests/test_hotlist_config.py -v`
Output:
```text
tests/test_hotlist_config.py::test_singleton_behavior PASSED             [ 16%]
tests/test_hotlist_config.py::test_default_values PASSED                 [ 33%]
tests/test_hotlist_config.py::test_get_and_set PASSED                    [ 50%]
tests/test_hotlist_config.py::test_save_and_load PASSED                  [ 66%]
tests/test_hotlist_config.py::test_legacy_bookmarks_migration PASSED     [ 83%]
tests/test_hotlist_config.py::test_legacy_config_hotlist_migration PASSED [100%]
============================== 6 passed in 0.06s ===============================
```

## Files Changed
- `src/atbcmder/core/hotlist_config.py` (New file)
- `src/atbcmder/resources/default_hotlist.xml` (New file)
- `tests/test_hotlist_config.py` (New file)

## Self-Review Findings
- **Completeness:** All required functionality for `HotlistConfig` and default resource seeding fully implemented and tested.
- **Quality:** Strict Python 3.12 type hints used throughout (`from __future__ import annotations`).
- **Discipline:** No external dependencies added; existing patterns from `FavTabConfig` and `Config` faithfully followed.
- **Testing:** 6/6 tests passing in 0.06s.

## Issues / Concerns
None.

## Code Review Fixes

### Addressed Issues
1. **Critical:** Fixed `HotlistConfig.get()` method signature to `*args: Any` to properly support positional default arguments (e.g. `cfg.get("hotlist", "add_target", False)`).
2. **Important:** Updated unit tests in `tests/test_hotlist_config.py` to explicitly verify positional default arguments alongside keyword default arguments.
3. **Minor:** Cleaned up macOS default path from `/System/Volumes/Data/Users/` to `/Users/` in `src/atbcmder/core/hotlist_config.py` and `src/atbcmder/resources/default_hotlist.xml`.
4. **Minor:** Corrected type hint from `*keys: str` to `*args: Any`.

### Verification Command & Output
Command: `PYTHONPATH=src pytest tests/test_hotlist_config.py -v`
Output:
```text
============================= test session starts ==============================
platform darwin -- Python 3.12.7, pytest-7.4.4, pluggy-1.6.0 -- /opt/homebrew/anaconda3/bin/python
cachedir: .pytest_cache
PySide6 6.11.1 -- Qt runtime 6.11.1 -- Qt compiled 6.11.1
rootdir: /Users/brainzhang/.gemini/antigravity/worktrees/ATBCmder/refactor_favorite_tabs_config
plugins: qt-4.5.0, anyio-4.13.0
collecting ... collected 6 items

tests/test_hotlist_config.py::test_singleton_behavior PASSED             [ 16%]
tests/test_hotlist_config.py::test_default_values PASSED                 [ 33%]
tests/test_hotlist_config.py::test_get_and_set PASSED                    [ 50%]
tests/test_hotlist_config.py::test_save_and_load PASSED                  [ 66%]
tests/test_hotlist_config.py::test_legacy_bookmarks_migration PASSED     [ 83%]
tests/test_hotlist_config.py::test_legacy_config_hotlist_migration PASSED [100%]

============================== 6 passed in 0.04s ===============================
```
