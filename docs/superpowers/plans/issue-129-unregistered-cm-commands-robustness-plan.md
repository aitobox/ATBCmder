# Plan — Issue #129

Test file: `tests/codereview/20261106_issue129/test_command_registry_misc.py`

1. RED: write tests for all items; run → fail.
2. `core/commands/{tab|window|network|mark|config|help|view|file}_commands.py`: add stubs.
3. `core/cmd_registry.py`: logger + warnings in `execute`.
4. `core/i18n.py`: `_accepts_language_arg(cb)` + dispatch.
5. `core/vfs_temp.py` (new) + `ui/main_window.py::_download_vfs_temp` uses
   `dir=vfs_temp_dir()`; `main.py` calls `purge_stale_vfs_temp_dirs()`.
6. `core/license_service.py`: `_mock_license_env()` helper used by `check`/`refresh`.
7. `core/config.py::write_xml` + `ui/editor/window.py` cleanup.
8. GREEN: focused tests, then `pytest tests/ -q` (baseline: 2 known failures).
