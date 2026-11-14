# Spec: Issue #202 — Cancellable permanent directory delete; Disk Analyze trash off the GUI thread

## Problem
- `DeleteWorker.run()` permanently deletes a directory with one `shutil.rmtree` call: no cancellation inside a large tree.
- `DiskAnalyzePanel._on_move_to_trash()` calls `send_to_trash` synchronously on the GUI thread; trashing a big folder on a slow volume freezes the window.

## Design
1. `core/file_ops.py`: new module helper `remove_tree_cancellable(path, cancelled)` (iterative `os.scandir` walk; `os.walk` was rejected because it descends into Windows junctions).
   - `os.walk(path, topdown=False, onerror=raise)`, never follows symlinks.
   - Before every unlink/rmdir, checks `cancelled()`; raises `InterruptedError("Cancelled")`, leaving everything not yet removed intact.
   - Files and symlinks (including symlinks to directories that appear in `dirnames`) are unlinked; real directories are `rmdir`-ed after their children; root removed last.
   - First OS error propagates (same contract as `shutil.rmtree`).
   - `DeleteWorker` uses it for the permanent-delete branch; `InterruptedError` -> log the item as cancelled and emit `finished(False, "Cancelled")`, matching `WipeWorker`.
2. `ui/system_tools/disk_analyze_panel.py`: after confirmation, start `DeleteWorker([target], use_trash=True)` with a non-blocking `FileOpProgressDialog`.
   - `progress` -> dialog, `cancel_requested` -> `worker.cancel`, `trash_unavailable` -> `TrashUnavailableDialog` then `resolve_no_trash` (standard flow; user may permanently delete or skip).
   - On finish: close dialog; failure (not "Cancelled") -> existing "Trash Error" warning; success -> status label + re-analyze. Thread deleted via `delete_thread_when_finished`.
   - Re-entry guard while a worker runs.
   - No new user-visible strings (reuses existing translated ones).

## Edge cases
Symlink to dir inside the tree (unlinked, target untouched); cancel before first entry; permission error mid-tree (reported, rest left); target vanishes between confirm and run (worker reports error); panel closed while worker runs (worker parented-less, deleted on finish).

## Task list
- [x] Task 1: Tests for cancellable tree removal (cancel mid-tree, symlink safety, full removal)
- [x] Task 2: Implement `remove_tree_cancellable` and wire into `DeleteWorker`
- [x] Task 3: Test that Disk Analyze trash does not run on the GUI thread and refreshes on completion
- [x] Task 4: Move Disk Analyze trash onto `DeleteWorker` + progress dialog
- [x] Task 5: Full test suite, grill-me audit
