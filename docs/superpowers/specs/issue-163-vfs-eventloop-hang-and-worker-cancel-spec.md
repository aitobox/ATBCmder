# Spec: Issue #163 — VFS event-loop hang race, uncancellable waits, dialog Esc bypass, sync tree fetch

Parent Epic: #156. Scope is limited to the four acceptance criteria of #163.

## Design decisions
1. **VFS temp transfer loop** (`_download_vfs_temp` / `_upload_vfs_temp`): shared helper
   `_run_vfs_transfer(worker, dlg, parent)` with a `done` flag set by `finished_signal`, `loop.exec()`
   only when not done and the thread is not finished, `dlg.cancel_requested` / `dlg.rejected` wired to
   `worker.cancel` + `loop.quit`. Workers are now parentless. After the loop: if the worker finished,
   bounded `wait()`; if the user cancelled while the worker is still blocked in I/O, the worker is
   abandoned via `delete_thread_when_finished()` (no GUI-thread `wait()`), and the call reports cancellation.
2. **Failed background connect**: `_open_vfs_file` shows the connect error once and returns, never
   starting `VFSDownloadWorker`. Every network scheme has a native driver, so the fsspec fallback only
   repeated the 15–30 s connect timeout.
3. **Esc / window close**:
   - `FileOpProgressDialog.reject()` triggers the Cancel path (`_on_cancel`). The first user reject keeps the
     dialog visible ("Cancelling..."), a second one hides it. Programmatic `close()` by the owner after the
     operation is complete does not emit `cancel_requested`.
   - `DownloadProgressDialog.reject()` cancels the download worker, detaches its signals (late
     `finished`/`error` are ignored on a closed dialog) and retires the thread with
     `delete_thread_when_finished`. Installation still cannot be interrupted.
   - `CheckUpdateDialog.reject()` detaches and retires the `FetchWorker`, and the delayed `start_check`
     is skipped once the dialog is closed.
4. **Tree path sync**: `DirTreeModel.index_from_path()` uses `fetchMore()` (grace-period async scan) instead
   of `_fetch_sync`. If a segment is still loading, the model remembers the target and emits
   `path_ready(path)` when a fetch completes; `DirTreeView` re-runs `sync_to_path`. `_insert_children()`
   emits a layout change when a fetched directory has no children so the expand arrow disappears.

## Task list
- [x] Task 1: Tests for VFS transfer loop (immediate finish, cancel, reject, stalled worker not waited)
- [x] Task 2: Implement `_run_vfs_transfer` helper and use it in download/upload
- [x] Task 3: Abort `_open_vfs_file` on failed connect (test + fix)
- [x] Task 4: `reject()` cancellation for FileOpProgressDialog, DownloadProgressDialog, CheckUpdateDialog (tests + fix)
- [x] Task 5: Async `index_from_path` + `path_ready` re-sync + empty-dir notification (tests + fix)
- [x] Task 6: Full test suite pass
- [x] Task 7: grill-me audit
