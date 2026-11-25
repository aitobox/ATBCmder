# Plan: Issue #259 — Redesign Background Operations dialog

Spec: `docs/superpowers/specs/issue-259-redesign-background-operations-dialog-spec.md`

1. `src/atbcmder/ui/queue_viewer_format.py` — `format_bytes`, `format_speed`, `format_eta`,
   `status_label`, `task_details`, `queue_tab_title`. Tests: `tests/vfs/test_queue_viewer.py`.
2. Rewrite `src/atbcmder/ui/queue_viewer.py`: per-tab `QTreeWidget`, `_ProgressDelegate`,
   `_rows: dict[int, QTreeWidgetItem]` per tab, `_schedule_refresh()` + `_refresh()`.
3. Buttons + `_update_buttons(idx)`; `_on_cancel/_on_pause_resume/_on_move/_on_clear` use
   `TransferQueue` API and report False results in `self.status_label`.
4. `MainWindow.cmd_OperationsViewer`: reuse `self._queue_viewer_dlg`.
5. `python -m scripts.sync_catalogs`; fill zh_CN (and other catalogs where cheap).
6. Tests: selection survives 50 refreshes and progress updates; cancel running and queued via
   button click; enablement matrix; clear completed; reopen returns the same instance.
   Update `tests/config/test_batch5_opts_net.py::test_p1_101_*` to the new API.
7. `pytest tests/ -q`, `ruff check src`.
