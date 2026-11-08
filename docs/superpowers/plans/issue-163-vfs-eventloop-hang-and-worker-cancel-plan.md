# Plan: Issue #163

TDD order per chunk: write test in `tests/codereview/20261107_issue163/`, run (fail), implement, run (pass).

- Chunk 1 (Tasks 1–3): `src/atbcmder/ui/main_window.py` — `_run_vfs_transfer`, download/upload refactor, `_open_vfs_file` early return.
  Test: `pytest tests/codereview/20261107_issue163/test_vfs_transfer_loop.py`
- Chunk 2 (Task 4): `src/atbcmder/ui/dialogs.py`, `src/atbcmder/ui/upgrade_dialog.py`.
  Test: `pytest tests/codereview/20261107_issue163/test_dialog_reject_cancel.py`
- Chunk 3 (Task 5): `src/atbcmder/core/tree_model.py`, `src/atbcmder/ui/tree_view.py`; update
  `tests/codereview/20261107_050000/test_ui_thread_blocking.py` (sync-fill expectation replaced by async).
  Test: `pytest tests/codereview/20261107_issue163/test_tree_async_sync.py tests/test_tree_model.py`
- Chunk 4 (Task 6): `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
