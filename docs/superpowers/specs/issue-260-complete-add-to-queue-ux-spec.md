# Spec: Issue #260 — Complete "Add To Queue" UX

Parent epic: #257 (step 3 of 3). Depends on #258 (engine) and #259 (viewer), both merged.

## Problem
Enqueuing from `CopyDialog` gives no feedback, F2 is documented but unbound, queued
failures are silently swallowed, and closing the app ignores running queue threads.

## Design
1. **CopyDialog**
   - `QShortcut(F2)` -> `_on_queue(0)` (matches `fcopymovedlg.pas` `cm_AddToQueue`, default queue).
   - Queue menu items show live counts: `Queue #N` when idle, `Queue #N (k active)` otherwise.
     Refreshed on construction, on `aboutToShow`, and in `retranslate_ui()`.
   - New `TransferQueue.active_count()` (queued + running + paused) used by the dialog and
     by `TransferQueueManager.total_pending()`.
2. **QueueIndicator** (`ui/queue_indicator.py`): compact tool button + mini progress bar
   placed in `right_panel.bg_ops_container`. Shows `Queue: N` and the aggregate percent of
   active tasks; hidden when no task is active. Listens to `queues_changed` / `task_progress`
   (both delivered on the GUI thread via queued connections). Clicking opens / raises
   `QueueViewerDialog` (`cmd_OperationsViewer`). Emits `active_changed` so the main window
   keeps the shared container visible. Retranslates on `LanguageChange`.
3. **_enqueue_copy_move**: after enqueue, panel status message `Added to Queue #N` and an
   immediate indicator refresh.
4. **_on_queue_task_finished**: failures (`not success`, task not cancelled, message not
   `Cancelled`) show a *modeless* error box (several failures never stack nested modal loops,
   and later queued tasks keep running) plus a panel message. Panels still refresh and moved
   selections are cleared.
5. **Shutdown**: `_has_active_operations()` also returns True for
   `get_queue_manager().has_active_tasks()`; the exit prompt count includes
   `total_pending()`; `_cancel_all_operations()` calls `cancel_all()` and waits for the queue
   threads with the existing bounded wait loop.

## Edge cases
- Queue index out of range -> manager falls back to queue 0; message uses the actual index.
- Paused tasks count as active (they would be lost on exit).
- Indicator survives retranslation; percent is 0 when sizes are unknown.
- Failure of a cancelled task (status `cancelled`) is never reported.

## Task list
- [x] Task 1: `TransferQueue.active_count()` + tests
- [x] Task 2: CopyDialog F2 shortcut and live queue counts + tests
- [x] Task 3: QueueIndicator widget + wiring into main window + tests
- [x] Task 4: Enqueue feedback and failure notifications + tests
- [x] Task 5: Shutdown safety (`_has_active_operations`, exit count, `_cancel_all_operations`) + tests
- [x] Task 6: i18n catalogs synced, full suite and ruff pass
- [x] Task 7: grill-me audit
