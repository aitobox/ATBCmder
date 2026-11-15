# Plan — Issue #231

Tests: `tests/codereview/20261114_120000/test_issue231_*.py`.

1. **Content scan** — `core/search_backends.py` DeepScanWorker: `if self._cancelled: break` in
   the chunk loop, then skip the file. Test: patch `open` to a reader that cancels the worker on
   the first chunk; assert no match emitted and `finished_search(…, True)`.
2. **Search dialog** — `ui/search_dlg.py`: `_detach_worker()` disconnects slots; `_stop_search()`
   cancels without waiting, retires via `delete_thread_when_finished`, and gates Start through
   `_on_stopped_worker_finished` (native `finished()`). `_start_search` returns early while gated.
   Tests: fake running worker → Start disabled, `_start_search` no-op, re-enabled after `finished`.
3. **Archive dialog** — `ui/archive_dlg.py`: same for `_on_stop`, `reject`, `done`; preview
   worker retired in `_load_preview` and on close. Tests mirror step 2.
4. **Sizing** — `core/fs_model.py` `calculate_dir_size` → DirSizeCalculator; cancel on
   `navigate_to`/`shutdown`. `cmd_CalculateSpace` → one background pass with summary.
   Tests: wait for `dir_completed`; GUI thread never calls `calc_dir_size`.
5. **Quit** — `ui/main_window.py` closes `_search_dialogs` in `_close_event`; `cm_Search` registers.
6. **Hidden tabs** — `FileSystemModel.set_results_visible`; `FilePanel._on_tab_changed` updates.
7. i18n sync, full suite, ruff.
