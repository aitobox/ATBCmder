# Issue #127 — UI-thread blocking in breadcrumb menu, tree model, and VFS open

Parent epic: #108 (Step 19 of 22). Scope strictly limited to audit items 52, 56, 57.

## Design

- **`core/background_call.py` — `BackgroundCall`**: runs a blocking callable on a
  daemon `threading.Thread`, waits a short grace period (150 ms). If finished in
  time the result is returned synchronously (local disks: no placeholder
  flicker, behaviour unchanged); otherwise `finished(result)` is delivered later
  on the GUI thread. Daemon threads (not a pool) so a hung mount cannot starve
  later scans or block exit.
- **Breadcrumb cascade (`ui/breadcrumb_bar.py`)**: `_scan_subfolders()` does the
  listing + per-child `has_subfolders` probe in the background. Slow scans show a
  disabled `tr("Loading…")` row; results for columns closed in the meantime are
  dropped. Per-subfolder `QFileIconProvider.icon(QFileInfo)` replaced by one
  cached generic folder icon.
- **Tree model (`core/tree_model.py`)**: icons cached per path; `fetchMore()`
  scans in the background (`TreeNode.loading` prevents duplicate scans,
  `canFetchMore` is False while loading). Results are sorted on insert with the
  *current* sort settings. `index_from_path()` keeps a synchronous fetch (path
  sync needs the rows now); a late async result for an already-filled node is
  ignored. Results arriving after the model was destroyed are ignored.
- **VFS open (`ui/main_window.py`)**: new `VFSConnectWorker` +
  `_connect_vfs_in_background()` (cancellable progress dialog; live sessions are
  reused instantly via `VFSSessionCache.get_session`). `_download_vfs_temp` /
  `_upload_vfs_temp` only reuse live sessions and let their workers connect.
  If the native connect fails, the download still tries the fsspec fallback
  (without a second blocking connect) and, if that fails too, shows the real
  connection error (`VFSSessionCache.last_error` / exception text) instead of
  swallowing it.

## Tradeoffs

- Breadcrumb folders now use the generic folder icon (special macOS folder icons
  lost) — the per-path lookup was the GUI-thread cost the audit flagged.
- `get_or_connect` cannot be interrupted; cancelling abandons the attempt and
  the worker deletes itself when it finishes.

## Task list

- [x] Task 1: `BackgroundCall` helper + tests
- [x] Task 2: Breadcrumb async/lazy submenu population + cached icon
- [x] Task 3: Tree model icon cache + async `fetchMore`
- [x] Task 4: VFS connect moved into workers, errors surfaced
- [x] Task 5: i18n for new strings (31 locales) via `scripts/update_issue127_i18n.py`
- [x] Task 6: Regression tests `tests/codereview/20261107_050000/test_ui_thread_blocking.py`; full suite green
