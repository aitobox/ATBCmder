# Plan: Issue #228

1. Write failing tests (`tests/codereview/20261114_issue228/`): FIFO in tree, FIFO selected
   directly, move with FIFO, symlink still copied, unreadable subdir on copy and move, sync
   compare-by-content with FIFOs, worker subprocess exits on stdin EOF during a conflict prompt.
   Tests run on the main thread with a SIGALRM guard so a hang fails instead of blocking.
2. Implement `_walk_reporting` and `_copyable_file_info` in `core/stream_copy_worker.py`.
3. Add `_is_regular_file` guard in `ui/sync_dirs_workers.py`.
4. Cancel the engine on stdin EOF in `worker/process_main.py`.
5. `scripts.sync_catalogs`, translate, `scripts.compile_mo`; `ruff check src`; full pytest.
