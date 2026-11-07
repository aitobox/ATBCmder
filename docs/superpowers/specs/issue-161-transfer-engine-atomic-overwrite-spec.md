# Issue #161 — Transfer engines: atomic overwrite, symlink, and folder-conflict safeguards

Parent epic: #156. Depends on #159 (closed): `CopyMoveWorker` is the reference behavior.

## Problem

The subprocess engine (`ProcessIOEngine` + `ProcessTransferWorker`) and the network engine
(`NetworkTransferWorker`) lack the data-safety guarantees `CopyMoveWorker` received:
overwrites truncate or delete the destination before the new data is complete, a followed
symlink is *moved* instead of copied, overwriting a folder can delete the source, folder
conflicts never reach the UI, cancelling before the child starts is ignored, and a
same-path VFS move deletes its own source.

## Design

### ProcessIOEngine (`worker/io_engine.py`)
- `copy_file` writes an existing destination's replacement to a sibling
  `.<name>.<hex8>.atbtmp` file (opened `xb`) and `os.replace()`s it only after the whole
  copy succeeded. Cancel/error unlink only the temp file; the original survives.
  Fresh destinations are written directly (cancel still removes the partial file).
- `_handle_dir_conflict` returns `(proceed, error)`. `OVERWRITE` refuses when source and
  destination overlap (same entry or ancestor/descendant, `_paths_overlap` as in
  `CopyMoveWorker`) and reports `rmtree` failures instead of silently merging.
- The directory branch refuses copying a directory into itself / its own subdirectory.
- `follow_links=True`: the link target is always *copied* (`is_move=False`); on move only
  the source link is unlinked, and only when the copy fully succeeded. Followed files go
  through the normal conflict check. Followed directories are tracked by `(st_dev, st_ino)`
  so link cycles are reported instead of recursing forever.
- A preserved (non-followed) symlink never replaces a real directory.

### ProcessTransferWorker / process_main
- New `dir_conflict_detected(str, str)` signal and `resolve_dir_conflict(resolution)`;
  the child sends `evt: dir_conflict` and handles `cmd: resolve_dir_conflict`
  (sets `engine.dir_resolution`). The UI already connects these via `hasattr`.
- `cancel()` sets `self._cancelled`; `run()` checks it before and right after `Popen`, so a
  cancel issued before the child exists ends the worker with `finished(False, "Cancelled")`.

### NetworkTransferWorker (`vfs/network_transfer.py`)
- Local `_copy_file_chunked` stages over existing destinations via `.atbtmp` + `os.replace`.
- Local file/symlink overwrite no longer deletes the destination first; a real directory is
  never replaced by a file or link (error instead).
- Uploads over an existing remote file (local→VFS and VFS→VFS) go to a sibling
  `.atbtmp` remote path; only after success is the old file removed and the temp renamed
  into place. Failure/cancel removes only the temp. (Works on backends where `rename`
  refuses existing targets — SFTP — or allows duplicates — Google Drive.)
- Same-VFS move where `src_path == dest_path` is reported as an error and touches nothing.
- Download/upload error strings use `safe_tr()` (existing translated messages are reused).

## Out of scope
Folder-conflict prompts for `NetworkTransferWorker` local folders; other epic subtasks.

## Task list
- [x] Task 1: ProcessIOEngine atomic `.atbtmp` file staging + tests
- [x] Task 2: ProcessIOEngine dir-overwrite overlap guard, self-copy guard, follow-links symlink move/cycle fixes + tests
- [x] Task 3: ProcessTransferWorker dir-conflict IPC + pre-Popen cancel + tests
- [x] Task 4: NetworkTransferWorker local `.atbtmp` staging and directory-replace guards + tests
- [x] Task 5: NetworkTransferWorker staged remote upload, same-path move guard, `safe_tr` messages + tests
- [x] Task 6: Full test suite, self-audit, review, PR
