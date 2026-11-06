# Plan: Issue #114 navigation consistency

1. Write `tests/codereview/20261106_230000/test_navigation_consistency.py` → run, expect RED.
2. `core/navigation_history.py`: add `snapshot()`, `restore(snap)`, `discard(path)`.
3. `core/fs_model.py`: `_nav_rollback` capture in `navigate_to`, commit in `_on_loaded`,
   `_rollback_navigation()` in `_on_isdir_result` (not dir) and `_on_load_error`;
   `history_back/forward` pass pre-move history snapshot; clear in search/semantic results.
4. `core/fs_model.py`: `split_archive_vfs_path()` used by `_load_vfs` and `navigate_parent`.
5. `ui/file_panel.py`: sandbox branch uses `model.last_failed_path`.
6. Run focused tests (GREEN), then `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
