# Issue #128 — Plan

Single chunk, TDD order. Test file: `tests/codereview/20261107_010000/test_fs_model_contract.py`.

1. Write tests for all items; run → confirm RED.
2. Fix `_on_batch` cap branch → finalize via `_on_loaded`.
3. Fix `set_flat_view` → `_is_navigation=True; _load_directory()`.
4. Rewrite `_apply_watcher_refresh` fast path (old mtimes first; dataChanged / layoutChanged / reset).
5. `_sort_entries`: `_primary_text()` + accent folding in `_name_key`.
6. `rowCount`/`columnCount` parent guard, `set_thumbnail_mode` guard, `mtime_str` guard,
   clear `_is_loading_flag` in `set_search_results`/`set_semantic_results`.
7. Run test file, `tests/test_fs_model*.py`, then full suite.
