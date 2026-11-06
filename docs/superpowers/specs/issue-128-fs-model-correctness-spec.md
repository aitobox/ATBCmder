# Issue #128 — FileSystemModel correctness (spec)

Scope: `src/atbcmder/core/fs_model.py` only (no downstream #130 module split).

## Design decisions (autonomous, >=90% confidence)
1. **Flat-view soft cap**: when the cap is hit in `_on_batch`, cancel the loader and
   finalize immediately by calling `_on_loaded(pending[:cap])` — a cancelled loader
   never emits `loaded`, so the model must finish the load itself.
2. **set_flat_view**: load directly with `_is_navigation=True` (via `_load_directory`)
   instead of `refresh()`, which resets `_is_navigation` to False. Search/semantic
   views keep using `refresh()`.
3. **Watcher fast path**: capture old mtimes *before* replacing entries (fixes
   `updated_files_position`). Commit the new order via: `dataChanged` if row order is
   unchanged; `layoutAboutToBeChanged`/`changePersistentIndexList`/`layoutChanged` if
   only the order changed; model reset if the visible row count changed.
4. **Sort**: case-insensitive primary key is accent-folded (NFKD, combining marks
   dropped, casefold) so `école` sorts next to `ecole`. Case-sensitive mode compares
   the case-preserving text ordinally (DC `cstCharValue`), pinyin for CJK keeps
   non-CJK characters' case.
5. **Model contract**: `rowCount`/`columnCount` return 0 for valid parents;
   `set_thumbnail_mode` emits nothing for an empty model; `mtime_str` returns "" on
   out-of-range timestamps; search/semantic results clear the loading flag.

## Task list
- [x] Task 1: Regression tests (RED) for each item incl. QAbstractItemModelTester
- [x] Task 2: Flat-view soft cap finalizes loading
- [x] Task 3: set_flat_view keeps navigation mode
- [x] Task 4: Watcher refresh: layoutChanged on reorder + updated_files_position
- [x] Task 5: Case-sensitive / accent-aware sort
- [x] Task 6: Model contract fixes (rowCount parent, thumbnail emit, mtime_str, loading flag)
- [x] Task 7: Full suite + i18n check
- [x] Task 8: grill-me audit
