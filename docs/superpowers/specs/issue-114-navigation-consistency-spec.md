# Spec: Issue #114 — Failed navigation leaves stale listing and corrupts history

## Problem
- `FileSystemModel._on_isdir_result` commits `_path`, history and `path_changed` before the
  directory listing is loaded. When loading fails (PermissionError, directory deleted between the
  is-dir check and the scan) the previous entries remain displayed under the new path, so F5/F7/etc.
  act in the wrong directory.
- `history_back()/history_forward()` move the history cursor before the target is validated; a dead
  target leaves the history pointing at a directory that is not displayed.
- `vfs:///a/b.zip` (no trailing slash) is not recognised as an archive: the archive splitter only tests
  proper prefixes of the path, and `navigate_parent` then falls to `dirname("")`.

## Design (decision: transactional navigation with rollback)
- The model keeps a snapshot of the **last committed navigation state** (`_nav_rollback`): path,
  flat-view flag, selection, hidden selection, and a `NavigationHistory.snapshot()`.
  - Taken when a navigation starts and no uncommitted navigation is pending (so chained
    navigations always roll back to the last *successfully displayed* directory).
  - `history_back/forward` take the history snapshot *before* moving the cursor and pass it in.
- Commit: a successful `_on_loaded` for the current loader token clears the snapshot.
- Rollback (is-dir check false, or loader error for the current token):
  restore path / flat view / selection / history, drop the dead target from the back/forward stacks
  (`NavigationHistory.discard`), emit `path_changed` if the path changed back, and reload the
  previous directory only if its entries were already cleared (flat view). If there was no previous
  path (first load) the stale listing is cleared instead.
- `set_search_results` drops any pending snapshot (it replaces the path and the view).
- Failed path is exposed as `last_failed_path` so the macOS-sandbox permission flow in
  `FilePanel._on_load_error` still offers access for the directory that actually failed and
  navigates there after access is granted.
- New helper `split_archive_vfs_path(uri) -> (archive_path, internal_path)` tests every prefix
  *including the full path*; used by `DirectoryLoader._load_vfs` and `navigate_parent`. When no
  archive can be found, `navigate_parent` does nothing instead of navigating to the CWD.

## Out of scope
No UI text is added (existing translated messages are reused), so no new i18n strings.

## Task list
- [x] Task 1: Regression tests (permission denied, deleted dir, history back to dead dir, archive paths)
- [x] Task 2: `NavigationHistory.snapshot/restore/discard`
- [x] Task 3: Transactional navigation commit/rollback in `FileSystemModel`
- [x] Task 4: `split_archive_vfs_path` + loader/navigate_parent fixes
- [x] Task 5: FilePanel sandbox flow uses `last_failed_path`
- [x] Task 6: Full test suite + grill audit
