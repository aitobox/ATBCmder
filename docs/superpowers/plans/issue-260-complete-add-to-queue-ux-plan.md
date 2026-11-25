# Plan: Issue #260 — Complete "Add To Queue" UX

Spec: `docs/superpowers/specs/issue-260-complete-add-to-queue-ux-spec.md`

Each chunk: write tests in `tests/vfs/test_queue_ux.py`, see them fail, implement, see them pass.

1. `src/atbcmder/core/transfer_queue.py`: add `active_count()`; reuse it in `total_pending()`.
2. `src/atbcmder/ui/copy_dialog.py`: F2 `QShortcut`; `_refresh_queue_labels()` on build,
   `aboutToShow`, `retranslate_ui`.
3. New `src/atbcmder/ui/queue_indicator.py`; create it in `MainWindow` next to the queue
   signal wiring; include it in `_sync_background_indicators_visibility()`.
4. `src/atbcmder/ui/main_window_file_ops.py`: feedback in `_enqueue_copy_move`, failure
   box in `_on_queue_task_finished`.
5. `main_window_file_ops.py` shutdown helpers and exit count in `main_window.py`.
6. `python -m scripts.sync_catalogs`, add translations, run full suite + ruff.

Verify: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/vfs tests/panels -q`
