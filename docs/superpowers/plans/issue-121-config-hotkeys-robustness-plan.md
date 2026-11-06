# Issue #121 — Implementation plan

TDD order; test file `tests/codereview/20261106_200000/test_config_robustness.py`.

1. Write failing tests:
   - non-numeric `attr_poll_interval` / `auto_refresh` scalar → Config loads, value == default
   - `Config.__new__` with `_load` raising → instance fully initialised with defaults
   - corrupt `atbcmder_hotkeys.xml` → backup created, save then writes valid file, backup keeps original bytes
   - backup failure → save does not overwrite corrupt file
   - legacy `<hotkeys>` block → migrated into `atbcmder_hotkeys.xml`, removed from atbcmder.xml; existing standalone file not overwritten
   - ZIP with one malformed XML → ValueError, live config unchanged, credentials not restored
   - ZIP with valid XML + wrong credential password → live config unchanged
2. `core/config.py`: `coerce_types`, `Config.__new__`, `_migrate_legacy_hotkeys`, `import_all_from_zip`.
3. `core/hotkeys.py`: backup + `_save_blocked`.
4. `core/credential_backup.py`: split decode / merge.
5. Run focused tests, `tests/test_config*.py`, `tests/test_hotkey*.py`, then full suite.
