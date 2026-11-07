# Issue #126 — Implementation plan

TDD per chunk: write test in `tests/codereview/20261106_120000/test_panel_performance.py`, see it fail, implement, see it pass.

1. Poll: test that a dir with a subdirectory + a symlink yields no `_do_refresh`, and that `_poll_attributes` does no `os.scandir` on the GUI thread (worker thread id check). Edit `core/fs_model.py` (`AttrPollWorker`, `scan_attr_snapshot`, `_update_attr_snapshot`, `_poll_attributes`, `shutdown`).
2. Thumbnails: test `data(DecorationRole)` does not call `_generate_image` synchronously and that a failed decode is not retried. Edit `core/thumbnail_manager.py`, `core/fs_model.py`.
3. Icons: test many per-path lookups do not evict the extension icon. Edit `core/fs_model.py`.
4. Auto-fit: test `set_filter` does not invoke `_auto_fit_columns`. Edit `core/fs_model.py` (flag), `ui/file_panel.py`.
5. Sort: test `_apply_panel_sort` calls `model.sort` exactly once. Edit `ui/main_window.py`.
6. Run full suite; baseline: 2 pre-existing visibility failures.
