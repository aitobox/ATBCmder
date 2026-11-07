# Spec: Issue #162 — FileSystemModel flat-view & quick-filter selection fixes

## Design
- **Selection key**: `_entry_key(e)` returns `e.path` in flat view (basenames collide across
  subdirectories) and `e.name` otherwise. `_on_loaded` matches by full path (`e.path or e.name`)
  so selection survives flat-view toggles.
- **Pending path selection**: `_pending_selected_paths` carries selected (visible + hidden)
  entry paths across a reload that discards the listing (flat-view toggle, rollback reload).
  `_load_directory()` captures it before clearing a flat listing and clears stale row indices.
- **Flat-view toggle as navigation**: `set_flat_view()` calls `_begin_navigation()` before
  changing `_flat_view`, so load errors roll back via `_rollback_navigation()`.
- **Flat-view refresh**: `_load_directory()` only clears the listing for navigations; a
  watcher/manual refresh keeps `_entries` until `_apply_watcher_refresh` diffs it by key.
- **Rollback**: snapshot stores `selected_paths`; reload branches restore it through
  `_pending_selected_paths`; the in-place branch restores rows and emits `dataChanged` +
  `_emit_selection_changed()`. Rolling back into flat view stops `_attr_poll_timer`; rolling
  back into normal view re-applies auto-refresh config.
- **Soft cap**: truncation bumps `_loader_token` before finishing the load so a queued
  `loaded` from the cancelled loader is ignored; the final status is the truncation warning.
- **Quick filter**: `set_filter()` emits `selection_changed`; `select_indices(add=False)`
  clears `_hidden_selected`; reloads keep hidden selections that still exist and are still
  filtered out (re-selecting them if they become visible).

## Task List
- [x] Task 1: Regression tests for soft-cap status, flat refresh selection, rollback, hidden selection
- [x] Task 2: Soft-cap status preservation and duplicate `_on_loaded` guard
- [x] Task 3: `set_flat_view` navigation/rollback + path-keyed selection across toggles
- [x] Task 4: Flat-view refresh keeps listing; watcher refresh keyed by `e.path` in flat view
- [x] Task 5: `_rollback_navigation` selection restore, signals, attr-poll timer
- [x] Task 6: Quick-filter `_hidden_selected` lifecycle fixes
- [x] Task 7: Full test suite pass and audit
