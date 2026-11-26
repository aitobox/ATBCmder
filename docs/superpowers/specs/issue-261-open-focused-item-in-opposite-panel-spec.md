# Spec: Open focused item in opposite panel via Cmd/Ctrl+Left/Right (#261)

## Goal
Add an opt-in File Views preference (`view.open_focused_in_opposite_panel`, default `False`)
that turns `cm_TargetEqualSource` (Ctrl+Left / Ctrl+Right / Alt+Z; Cmd on macOS) into
Double Commander's `DoTransferPath` behaviour: open the focused item in the opposite panel.

## Behaviour (toggle ON)
| Focused item | Opposite panel navigates to |
|---|---|
| Directory / symlink to directory | that directory (`entry.path`) |
| `..` | parent of the active panel's path (same rules as `navigate_parent`: local, archive VFS, chained VFS, network VFS); at a VFS root, falls back to the current path |
| Supported archive (local or nested VFS) | archive VFS listing (`vfs://<path>/` or `vfs://<scheme>://::<target>/`) |
| Regular file / unsupported archive | the active panel's current path, with the file focused (DC `SetActiveFile`); in search/semantic results, the file's parent directory |
| Nothing focused | the active panel's current path (old behaviour) |

Toggle OFF: unchanged — opposite panel mirrors the active panel's current path.

## Design decisions
- Extract `FileSystemModel.parent_target()` (pure: returns `(parent, child_name)` or `None`) from
  `navigate_parent()` so `..` reuses the exact parent rules without navigating the source panel.
- Extract `archive_vfs_uri(path)` into `core/fs_loaders.py`; `FilePanelTab._on_activated_entry`
  and the new command share it (same extension table and `get_driver` probe).
- Locked opposite tabs: navigation goes through `navigate_to`, so the existing
  `navigation_guard` (lock modes, dirs-in-new-tab) applies unchanged.
- Broken symlinks are reported with `is_dir=False` and therefore fall back to the current path.

## Task list
- [ ] Task 1: Config default + File Views checkbox/hint (load/save/retranslate, i18n catalogs)
- [ ] Task 2: `parent_target()` refactor of `navigate_parent()` with no behaviour change
- [ ] Task 3: Shared `archive_vfs_uri()` helper used by panel activation
- [ ] Task 4: `cmd_TargetEqualSource` toggle-ON resolution (dir, `..`, archive, file, empty)
- [ ] Task 5: Tests (config default, page load/save/retranslate, OFF/ON behaviours)
- [ ] Task 6: Full test suite + ruff, grill audit
