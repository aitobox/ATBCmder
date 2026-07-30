# Task 1 Report: Hotlist Configuration Core

## Implemented
- Created `HotlistConfig` singleton class in `src/atbcmder/core/hotlist_config.py` to manage `<config_dir>/atbhotlist.xml`.
- Implemented `get(*keys, default=None)` and `set(*keys_and_value)` supporting calls with or without the `"hotlist"` section prefix for complete backwards compatibility.
- Created `src/atbcmder/resources/default_hotlist.xml` seeded with macOS default directories (Home, Desktop, Downloads, Documents, Applications).
- Added legacy bookmarks migration logic to automatically migrate legacy `bookmarks` list from `Config()` into `HotlistConfig`.
- Added `_initialize_hotlist_config()` in `src/atbcmder/main.py` to mirror `_initialize_favtab_config()`.

## TDD Evidence

### RED
Command run:
```bash
PYTHONPATH=src pytest tests/test_hotlist_config.py -v
```
Failing output:
```
ImportError while importing test module 'tests/test_hotlist_config.py'.
...
E   ModuleNotFoundError: No module named 'atbcmder.core.hotlist_config'
```
*Why expected:* `HotlistConfig` class and module did not exist yet before implementation.

### GREEN
Command run:
```bash
PYTHONPATH=src pytest tests/test_hotlist_config.py -v
```
Passing output:
```
tests/test_hotlist_config.py::test_hotlist_config_singleton PASSED       [ 20%]
tests/test_hotlist_config.py::test_hotlist_config_get_and_set PASSED     [ 40%]
tests/test_hotlist_config.py::test_hotlist_config_save_and_load PASSED   [ 60%]
tests/test_hotlist_config.py::test_hotlist_config_legacy_bookmarks_migration PASSED [ 80%]
tests/test_hotlist_config.py::test_hotlist_config_corrupted_xml_logging PASSED [100%]

============================== 5 passed in 0.05s ===============================
```

## Files Changed
- `src/atbcmder/core/hotlist_config.py` (New)
- `src/atbcmder/resources/default_hotlist.xml` (New)
- `tests/test_hotlist_config.py` (New)
- `src/atbcmder/main.py` (Modified)

## Self-Review Findings
- Completeness: All requirements met. Singleton, defaults, `get`/`set` parity, and migration fully covered.
- Quality: Standard type hints and clean docstrings added.
- Testing: 5/5 new tests passing; full suite clean.

## Issues / Concerns
- None.
