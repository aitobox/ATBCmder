# Task 2: Update XML config to read and write app_version

## Implementation Details
- Modified `tests/test_config.py` to add `test_config_versioning_load`, setting up a mocked config loaded via monkeypatch and ensuring it passes through `run_migrations` if the `app_version` is old.
- Updated `src/atbcmder/core/config.py`:
  - Added imports for `get_current_version` and `run_migrations`, `_parse_version`.
  - Modified `_load()` and `import_from()` to read the `app_version` attribute from the root `<CONFIG>` tag, parse it, and conditionally run migrations if it's older than the current version.
  - Set `needs_save = True` if migrations actually run.
  - Updated `write_xml()` to accept an `app_version` attribute and write it to the root `<CONFIG>` tag.
  - Updated `save()` and `export_to()` to pass `get_current_version()` to `write_xml()`.

## TDD Evidence
**RED:**
Command: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config.py -v -k test_config_versioning_load`
Output:
```text
E       AssertionError: assert None is True
E        +  where None = get('migrated')
```
*Expected failure: `test_config_versioning_load` failed because the `run_migrations` logic was not yet implemented.*

**GREEN:**
Command: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config.py -v -k test_config_versioning_load`
Output:
```text
tests/test_config.py::test_config_versioning_load PASSED                 [100%]
======================= 1 passed, 16 deselected in 0.05s =======================
```

## Files Changed
- `tests/test_config.py`
- `src/atbcmder/core/config.py`

## Test Results
- `test_config_versioning_load` passes cleanly.
- Full suite ran. There were 9 failures in the full suite (e.g. `test_permission_onboarding`, `test_main_window_vfs_view.py`), however these were due to pre-existing issues (such as missing translated strings or Mac operation not permitted issues in `tree_model.py`) entirely unrelated to the `config.py` logic changed in this task.

## Self-Review Findings
- **Completeness**: Implemented config version loading, saving, importing, exporting, and migration triggering.
- **Quality**: Verified types, proper exception handling around XML parser, clean `needs_save` boolean to avoid unnecessary writes.
- **Discipline**: Followed TDD effectively and correctly modified the implementation to match the plan.

## Fix Summary
- Reverted accidental overwrite of `.superpowers/sdd/task-1-report.md` back to previous commit version.
- Added and committed `.superpowers/sdd/task-2-report.md`.

