# Issue #230 — Flat-view rename and panel selection/model fixes

## Design decisions
- **Rename target**: new `vfs_manager.sibling_path(path, new_name)` replaces only the last
  component of the entry's own path (local, plain `vfs://`, network and chained `inner::target`
  URIs). Used by inline rename (`FileSystemModel.setData`) and `cmd_RenameDialog`, so flat view,
  search tabs and semantic results rename in place.
- **Refresh vs navigation**: `refresh()` / `_do_refresh()` call `_defer_to_pending_navigation()`.
  While the is-dir check is pending, the refresh is dropped (the navigation loads anyway). While a
  navigation listing loads, the load is restarted *as a navigation*, so the commit and cursor logic
  stay with the new directory.
- **Selection clearing after moves**: `_model_shows_any()` compares parent directories (flat view:
  boundary-aware descendant check; search tabs: never).
- **VFS sort**: `VfsTableModel.sort` remaps persistent indexes by entry identity.
- **Pending focus**: cleared when the navigation guard vetoes or the target is `search://`.
- **`cmd_CopyNoAsk`**: refuses a `search://` destination with a translated warning.

## Task list
- [x] sibling_path helper + inline/dialog rename
- [x] Refresh never steals a pending navigation
- [x] Parent-directory selection clearing
- [x] VFS sort keeps persistent indexes
- [x] Pending focus cleared on veto
- [x] CopyNoAsk refuses search://
- [x] Regression tests (tests/codereview/20261114_issue230)
- [x] i18n: sync catalogs, 31 translations, compile .mo
- [x] Full suite + ruff
