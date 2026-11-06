# Issue #123 — Transfer queue hangs on folder conflicts; worker lifecycle

## Decisions
- **Directory conflicts in the queue**: `TransferQueue`/`TransferQueueManager` gain `dir_conflict_detected(task, src, dest)`. MainWindow shows `DirConflictDialog` and answers via `task.worker.resolve_dir_conflict`. With no listener (headless/tests), the queue answers `"skip"` at once: non-destructive and consistent with the existing file-conflict fallback. The listener check looks at the manager's receivers, because the manager always relays queue signals (so the old `isSignalConnected` check on the queue was always true and could hang file conflicts as well).
- **Early cancel**: `TransferTask.cancel_requested` is set under the queue mutex. `run()` checks it right after creating the worker; if it is set, the worker is never started and the task finishes as cancelled.
- **Worker deletion**: renaming the custom `finished(bool, str)` signal would touch about 100 call sites in 6 worker classes. Instead, `utils.qt_utils.delete_thread_when_finished()` connects the native `finished()` (by its C++ signature, since the Python attribute is shadowed) to `deleteLater` and keeps a Python reference until then, so neither Qt nor GC can destroy a running thread. This is a deliberate departure from the literal "rename" criterion, with the same safety result.
- **Double error dialog**: `_connect_worker_completion()` connects `operation_completed` if the worker has it, otherwise `finished`. It never connects both.
- **stderr deadlock**: `ProcessTransferWorker._run_transfer` drains stderr on a daemon thread (keeping a bounded tail) while it reads stdout.

## Tasks
- [x] Queue forwards dir conflicts / default policy; never blocks
- [x] Cancel flag on task honored after worker creation
- [x] Deletion tied to native QThread.finished
- [x] One error dialog per failure
- [x] stderr drained concurrently
- [x] Tests: queued copy into existing folder completes; early cancel honored
- [x] No new user-visible strings (reuses translated DirConflictDialog)
