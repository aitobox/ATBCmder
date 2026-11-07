# Issue #126 — File panel performance (spec)

Parent epic #108, step 18/22. Scope strictly limited to audit items 49, 50, 53, 54, 55.
Module splitting (#130) and breadcrumb/tree/VFS blocking (#127) are out of scope.

## Design decisions (autonomous, >=90% confidence)

1. **Attribute poll (item 49)** — root cause: snapshot stores `FileEntry.size` (`-1` for
   directories, or the calculated dir size) while the poll compared `stat().st_size`
   (following symlinks). Every directory/symlink looked changed → full reload each poll.
   - Snapshot key becomes `(-1 if is_dir else size, mtime)` on both sides.
   - Poll scan mirrors `FileEntry.__init__` exactly: `is_dir(follow_symlinks=True)`,
     `stat(follow_symlinks=False)`, same OSError fallback.
   - Scan runs in `AttrPollWorker(QThread)`; the GUI thread only compares dicts.
     A tick is skipped while a poll worker is still running; results are dropped when the
     path or generation changed (navigation/shutdown). Retired via
     `delete_thread_when_finished` (same pattern as `ColorTagLoader`).
   - `os.path.isdir(self._path)` is no longer called on the GUI thread per tick; a
     vanished directory makes the worker return `None` (no reload; the watcher handles it).
2. **Thumbnails (item 50)** — `data(DecorationRole)` never decodes or stats:
   memory-only lookup keyed by the entry's known `mtime`; misses fall back to the system
   icon and queue `request_async`. The worker loads the disk cache or decodes, saves the
   PNG off-thread. Failures are recorded in a bounded negative cache (keyed with mtime, so
   an edited file is retried). Ready thumbnails trigger one coalesced `dataChanged`
   (50 ms timer) for column 0. Memory cache raised 150 → 512 (≈18 MB at 96 px). Pending
   decodes are cancelled on navigation.
3. **Icon caches (item 53)** — type icons (folder/extension/default) and per-path icons
   live in separate LRUs, so per-path lookups cannot evict extension icons. Extensions
   whose provider icon is null are negatively cached; the `os.path.exists` stat is dropped.
4. **Auto-fit (item 54)** — skipped for filter-triggered model resets (each quick-filter
   keystroke); sample cap 2000 → 500 rows; the `..` row check is done once per row instead
   of once per row × column.
5. **Double sort (item 55)** — `setSortIndicator` already makes the sorting-enabled view
   call `model.sort`; the explicit call is made only when the indicator does not change.

No new UI strings are introduced (i18n requirement satisfied trivially).

## Task list
- [x] Task 1: Attribute poll like-for-like snapshot + background `AttrPollWorker`
- [x] Task 2: Async thumbnails with negative cache, larger memory cache, coalesced repaint
- [x] Task 3: Separate type/path icon caches with negative ext cache
- [x] Task 4: Auto-fit skipped on filter resets, fewer samples, single `..` check
- [x] Task 5: Single sort when changing sort column
- [x] Task 6: Tests (`tests/codereview/<ts>/test_panel_performance.py`) + update affected tests
- [x] Task 7: Full test suite + grill audit

## Verification
- `tests/codereview/20261107_040000/test_panel_performance.py`: 10/10 (all RED before the fix; double sort observed as 2 calls).
- Full suite: 3684 passed, 4 skipped, 0 failed.
