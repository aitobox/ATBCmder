# Issue #130 — Split `ui/sync_dirs_dlg.py` (PR 2 of 4)

PR 1/4 (#152) split `core/fs_model.py`. This PR covers only `ui/sync_dirs_dlg.py`
(4233 lines). `main_window.py` and `file_panel.py` follow in later PRs, so #130
stays open.

## Design
Split by responsibility. No logic changes: code blocks are moved verbatim
(checked by diffing the concatenated bodies against `main`).

| New module | Contents |
|---|---|
| `ui/sync_dirs_common.py` (225) | `OP_*` constants, `_MTIME_TOLERANCE_SECS`, `SyncDiffItem`, stat/snapshot/overlap helpers, `_StaleSyncActionError`, `SyncTableWidgetItem`, `_format_file_size`, `_format_mtime`, `_reveal_in_finder` |
| `ui/sync_dirs_workers.py` (2236) | `SyncCompareWorker`, `SyncExecuteWorker` (QThreads) |
| `ui/sync_dirs_subdialogs.py` (300) | `OverwriteConfirmDialog`, `SyncPerformDialog`, `SyncErrorsDialog` |
| `ui/sync_dirs_dlg.py` (1585) | `SyncDirsDialog`, plus re-exports of every moved name |

## Decisions
- **Re-export instead of rewriting imports.** `main_window` lazy-loads
  `atbcmder.ui.sync_dirs_dlg.SyncDirsDialog`, and tests import workers, dialogs
  and helpers from `sync_dirs_dlg`. Re-exporting the same objects keeps them working.
- **Monkeypatch compatibility.** `SyncDirsDialog` looks up `QMenu` and
  `_reveal_in_finder` through the `sync_dirs_dlg` globals, so the existing
  `monkeypatch.setattr("atbcmder.ui.sync_dirs_dlg.…")` calls still take effect.
- **Patch target that had to move.** `_path_snapshot` is called only by the
  workers, so the two tests that patch it now target `sync_dirs_workers`.
- **Only orphaned imports removed.** Imports the split left unused in
  `sync_dirs_dlg` were removed. `QAction`, already unused before the split, stays.
- **i18n.** No UI strings were added or changed. The `tr()`/`safe_tr()`/`ntr()`
  calls moved verbatim, so the gettext msgids are unchanged. The `#:` source
  locations in `.po` files are left alone, as in PR 1/4.

## Task list
- [x] Run the baseline full suite on `main`
- [x] Move code into `sync_dirs_common` / `sync_dirs_workers` / `sync_dirs_subdialogs` (verbatim)
- [x] Write minimal import headers; flake8 `F` checks are clean
- [x] Add re-exports in `sync_dirs_dlg`; point the 2 `_path_snapshot` patches at `sync_dirs_workers`
- [x] Add `tests/test_sync_dirs_split.py` to check re-export identity and module ownership
- [x] Full suite: same results as the baseline

## Verification
- Baseline (`main`, cc85643a): 3697 passed, 7 skipped, 2 failed. The two failures
  (`test_status_ignores_desktop_path_and_locale`, `test_mac_breadcrumb_bar_chevron_menu`)
  are in modules this PR does not touch.
- Branch: 3707 passed, 4 skipped, 0 failed (5 new guard tests).
- Focused suites (sync dirs, worker lifecycle, safety fixes, i18n gaps, memory, settings): 194 passed.
