# Issue #200 — Wipe and copy hang on FIFOs and other special files

## Problem
`open()` on a FIFO blocks until a writer appears. `wipe_path`, `CopyMoveWorker._copy_file_chunked`
and `ProcessIOEngine.copy_file` opened every non-directory entry, so a FIFO anywhere in a tree hung
the worker forever; the cancel flag was never reached. Reproduced for all three paths.

## Design
- **Wipe**: overwrite passes only for regular files (`stat.S_ISREG(os.lstat(path).st_mode)`).
  FIFOs, sockets and device nodes have no data of their own to destroy, so they are unlinked
  without being opened (same as symlinks today).
- **In-process copy/move** (`CopyMoveWorker`): `_copy_file_chunked` stats the source first; a
  non-regular file is reported (`Skipped special file '%s': not a regular file`) and skipped. This
  covers both plain entries and followed symlinks. A same-device move still renames the FIFO
  (rename never opens it). A move leaves the skipped FIFO in the source.
- **Subprocess engine** (`worker/io_engine.py`): `copy_file` records the same message in a new
  `ProcessIOEngine.errors` list and returns `(True, "Skipped")`, so one FIFO does not abort the rest
  of the tree. `process_main` reports collected errors as a failed `finished` event.
- Recreating FIFOs with `os.mkfifo` was considered and rejected: device nodes and sockets cannot be
  recreated portably anyway, and the original Double Commander copies only regular files.

## Task list
- [x] Task 1: Regression tests (FIFO in tree: wipe, copy, move; in-process worker and subprocess engine; cancellation)
- [x] Task 2: Wipe unlinks special files without opening them
- [x] Task 3: In-process copy/move skips special files with a reported error
- [x] Task 4: Subprocess engine skips special files, collects and reports errors
- [x] Task 5: i18n for the new message (pot + 31 locales, .mo recompiled)
- [x] Task 6: Full test suite and audit
