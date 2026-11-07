# Plan — Issue #127

1. `BackgroundCall` (sync-within-grace / async-after) → verify: unit tests for fast, slow, exception, GUI-thread delivery.
2. Breadcrumb: `_scan_subfolders` + `_fill_column` split; placeholder; stale-column guard → verify: `tests/test_breadcrumb_bar.py` + new placeholder/stale/icon tests.
3. Tree model: `_scan_entries`, `_insert_children`, `loading` flag, icon cache, sync `index_from_path` → verify: existing tree tests + new async/cache tests.
4. VFS: `VFSConnectWorker`, `_connect_vfs_in_background`, `get_session` reuse in download/upload, error surfacing → verify: `tests/test_main_window_vfs_view.py` (mocks updated for `get_session`) + new thread/error tests.
5. i18n: `python -m scripts.update_issue127_i18n` → verify: zh_CN lookup.
6. Full suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q` → 3697 passed, 4 skipped.
