# Spec: Harden TransferQueue engine (#258)

Parent epic: #257 (step 1 of 3). Scope is the engine only; the Background
Operations dialog redesign (#259) and the Add-To-Queue UX (#260) are out of scope.

## Problems
- Finished tasks vanish from `TransferQueue.tasks`; `remove_completed()` filters a deque that
  only ever holds queued tasks, so it is dead code.
- `cancel_task()` mutates `status` outside the mutex, emits no `queue_changed` for the running
  task, and `ProcessTransferWorker.cancel()` only writes an IPC command, so a child stuck in
  blocked I/O never stops.
- Worker progress is never forwarded; `TransferTask` has no live progress fields and no stable id.
- No pause/resume, reorder, cancel-all or "is anything active" API for shutdown.
- Latent race: `run()` clears `_running` and then the thread takes a moment to exit; an
  `enqueue()` in that window calls `QThread.start()` on a still-running thread, which is a no-op,
  so the new task sits forever.

## Design
- `TransferTask` gains `task_id` (process-wide `itertools.count`), progress fields
  (`current_file`, `bytes_done`, `bytes_total`, `files_done`, `files_total`, `speed_bps`,
  `eta_seconds`, derived `percent`), `paused` flag, and `STATUS_PAUSED`.
- `TransferQueue` keeps three collections under `_mutex`: `_current`, `_tasks` (pending, FIFO),
  `_history` (finished, capped at `HISTORY_LIMIT = 200`, oldest dropped). `tasks` returns
  current + pending + history for display; new `pending_tasks` / `history` / `find_task(task_id)`.
- `remove_completed()` clears `_history` and emits `queue_changed`.
- `cancel_task()`: everything under `_mutex`; queued -> moved to history as cancelled; running ->
  status cancelled, worker `cancel()` (wakes conflict + pause waits in all in-process workers),
  wakes the queue's own pause wait; always emits `queue_changed`. Returns bool.
- `pause_task()` / `resume_task()`: queued task -> `STATUS_PAUSED`, skipped by `run()` (the thread
  exits if only paused tasks remain; resume restarts it). Running task -> forwarded to the worker;
  if the worker does not exist yet, `run()` waits on a `QWaitCondition` before starting it.
- `move_task_up()` / `move_task_down()` reorder pending tasks.
- `run()` connects `worker.progress_detailed` (DirectConnection) to update the task under the
  mutex and emits `task_progress(task)` throttled to one per `PROGRESS_INTERVAL = 0.2 s`.
- `_ensure_started()` waits for a just-finishing thread before calling `start()` (fixes the race).
- `TransferQueueManager`: relays `task_progress`, adds `cancel_all()`, `has_active_tasks()`,
  `wait_all(timeout_ms)` for shutdown, `find_task(task_id)`.
- `ProcessTransferWorker`: `cancel()` arms a watchdog (`CANCEL_GRACE_SECONDS = 3`) that terminates
  the child if it does not exit; a cancelled run reports "Cancelled" instead of "terminated
  unexpectedly"; pause before start is remembered and re-sent after "start".
- `CopyMoveWorker.run()` / `NetworkTransferWorker.run()` no longer reset `_paused`, so a pause
  requested before start is honoured (workers are not reused).

## Task list
- [ ] Task 1: TransferTask id, progress fields, paused status
- [ ] Task 2: Task history retention, `remove_completed()`, display ordering, start race fix
- [ ] Task 3: Reliable `cancel_task()` for queued and running tasks (incl. conflict-blocked)
- [ ] Task 4: ProcessTransferWorker cancel watchdog and pause-before-start
- [ ] Task 5: Progress forwarding with throttled `task_progress`
- [ ] Task 6: pause/resume, move up/down, manager `cancel_all()` / `has_active_tasks()` / `wait_all()`
- [ ] Task 7: Tests, full suite, ruff, i18n check
