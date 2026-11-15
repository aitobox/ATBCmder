# Issue #228: Stream copy and sync drop unreadable subtrees and hang on special files

## Problem
- fsspec `walk()` omits unreadable subdirectories, and it does not forward `on_error` to its
  recursive calls, so even a callable only sees a failure on the root. Copy reported success and
  a move ran `rm -r` on the source.
- `walk()` returns FIFOs/sockets/devices (type `"other"`) among `files`; `open()` on a FIFO blocks.
- Sync compare-by-content opened FIFOs, hanging the compare thread.
- The transfer subprocess never noticed stdin EOF, so a pending conflict prompt spun forever.

## Design
- `_walk_reporting(fs, root, on_error)` in `core/stream_copy_worker.py`: top-down walk on
  `fs.ls(detail=True)` that reports every unlistable directory. Errors are counted into
  `_copy_errors`, so a move only removes the files that were really moved.
- `_copyable_file_info(fs, path, info)`: regular files stream; links stream only when they resolve
  to a regular file (keeps the existing follow-link behaviour); everything else is skipped with
  "Skipped "%s": not a regular file." and counted as an error. A special file selected directly
  gets the same message instead of a misleading "file not found".
- `ui/sync_dirs_workers.py`: `_is_regular_file()`; content comparison only when both sides are
  regular files, otherwise the size/date comparison applies. `_files_equal_by_content` refuses
  non-regular files as a second guard.
- `worker/process_main.py`: when the stdin loop ends at EOF, set `engine.cancelled`. The GUI never
  closes the child's stdin mid-transfer, so EOF means the parent is gone.

## Decisions
- Symlinks to files are still copied as content (no regression for the common case); recreating
  links on arbitrary VFS backends is out of scope.

## Task list
- [x] Reporting walk with error counting; move keeps unread subtrees
- [x] Skip non-regular entries with a reported error
- [x] Sync compares contents only for regular files
- [x] Worker process cancels on stdin EOF
- [x] Regression tests in tests/codereview/20261114_issue228/
- [x] i18n: 2 new strings translated in all 31 catalogs, .mo recompiled
- [x] Full test suite + ruff
