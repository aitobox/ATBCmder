# Plan: Issue #162

All changes in `src/atbcmder/core/fs_model.py`; tests in `tests/test_fs_model_flat_selection.py`.

1. Write tests (TDD) — run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model_flat_selection.py -q`, expect failures.
2. Add `_entry_key`, `_selection_paths`, `_pending_selected_paths`, `_restore_selection_by_keys` helpers.
3. Rewire `set_flat_view`, `_load_directory`, `_begin_navigation`, `_rollback_navigation`.
4. Rewrite keying in `_apply_watcher_refresh` and `_on_loaded`; preserve hidden selection.
5. Soft-cap token bump + `_emit_loaded_status`.
6. `set_filter` / `select_indices` fixes.
7. Run new tests, then `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
