# Issue #130 — Split `core/fs_model.py` (PR 1 of 4)

The issue asks for one PR per module. This PR covers only `core/fs_model.py`
(3211 lines). `main_window.py`, `sync_dirs_dlg.py` and `file_panel.py` follow
in later PRs, so #130 stays open.

## Design
Split by responsibility. No logic changes: code blocks are moved verbatim.

| New module | Contents |
|---|---|
| `core/fs_entry.py` | `COLUMNS`/`COL_IDX`/`NUM_COLS`, `_col_names`, `_path_match_key`, `_fold_accents`, `FileEntry`, `_get_owner`, `_format_size` |
| `core/fs_loaders.py` | `IsDirChecker`, `DirectoryLoader` (local/flat/archive/network VFS), `split_archive_vfs_path`, `ColorTagLoader`, `_attr_key`, `scan_attr_snapshot`, `AttrPollWorker` |
| `core/fs_icons.py` | Type/path icon LRU caches, `_icon_for_entry`, thumbnail singleton, `_thumbnail_for_entry` |
| `core/fs_model.py` | `FileSystemModel` and `_safe_isdir_result`, plus re-exports of every moved name |

## Decisions
- **Re-export instead of rewriting imports.** About 15 modules import these names
  from `fs_model`. Re-exporting the same objects keeps them working.
- **Monkeypatch compatibility.** `FileSystemModel` looks up `DirectoryLoader`,
  `IsDirChecker` and `ColorTagLoader` through the `fs_model` globals, so
  `monkeypatch.setattr(fs_model, "DirectoryLoader", ...)` still takes effect.
- **Patch targets that had to move.** `do_isdir` is now used only in `fs_loaders`
  and `Config` only in `fs_entry`, so two tests now patch those modules.
- **Only orphaned imports removed.** Imports the split left unused in `fs_model`
  were removed. Imports that were already unused before the split stay as they are.
- **i18n.** No UI strings were added or changed. The `tr()` calls moved verbatim,
  so the gettext msgids are unchanged.

## Task list
- [x] Run the baseline full suite on `main`
- [x] Move code into `fs_entry` / `fs_loaders` / `fs_icons` (verbatim)
- [x] Write minimal import headers; pyflakes reports no undefined names
- [x] Add re-exports in `fs_model`; point the 2 internal patch targets at the new modules
- [x] Add `tests/test_fs_model_split.py` to check re-export identity and the shared cache
- [x] Full suite: same results as the baseline
