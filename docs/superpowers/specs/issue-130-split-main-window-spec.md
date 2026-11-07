# Issue #130: Split `ui/main_window.py` (PR 4 of 4)

PRs 1–3 (#152, #153, #154) split `core/fs_model.py`, `ui/sync_dirs_dlg.py` and
`ui/file_panel.py`. This last PR splits `ui/main_window.py` (9418 lines) into `main_window.py` (3168 lines) plus 18 modules. After it
merges, #130 can close.

## Design
`main_window.py` holds one 8.5k-line `MainWindow` class plus ~800 lines of
module-level helpers. Two kinds of moves, both verbatim (no logic changes):

1. **Module-level code** moves along its existing boundaries:

| New module | Contents |
|---|---|
| `ui/main_window_hotkeys.py` | pynput/Carbon key mapping, `_CarbonGlobalHotkeyListener`, `_load_pynput_hotkeys`, `GlobalHotkeyWorker` |
| `ui/main_window_support.py` | `SemanticCommandEdit`, macOS QuickLook/Spotlight import, `TrashUnavailableDialog`, `CMD_ALIASES`, small helpers, `AUDIO_EXTS` |

   The VFS workers (`VFSConnectWorker`, `VFSDownloadWorker`, `VFSUploadWorker`)
   **stay** in `main_window.py`. Their `run()` uses `VFSSessionCache`, and tests patch
   `main_window.VFSSessionCache` while driving them.

2. **`MainWindow` methods** move into plain-Python mixins, grouped by the section of
   the class they came from. `MainWindow` inherits them all, before `QMainWindow`:

| Mixin module | Responsibility |
|---|---|
| `main_window_window.py` | appearance, global-hotkey status, update checks, tray, geometry |
| `main_window_toolbar.py` | toolbars, function-key bar, footer, license badge |
| `main_window_menus.py` | menu bar (`_init_menu`), shortcuts sync, favorites menu, open-with |
| `main_window_open.py` | viewers/editors, external-app fallback, VFS temp files, Spotlight |
| `main_window_panel_commands.py` | navigation, sorting, marking, tab commands |
| `main_window_audio.py` | background audio player |
| `main_window_file_ops.py` | copy/move/delete orchestration, background indicators, conflicts |
| `main_window_file_commands.py` | mkdir/rename/links/selection/clipboard/misc file commands |
| `main_window_navigation.py` | command line, hotlists, history, favorite tabs, layout, `_execute_cmd` |
| `main_window_app_commands.py` | help, updates, tutorial, log, list/tab files |
| `main_window_network.py` | drives, VFS list, network connections |
| `main_window_config_commands.py` | config, import/export, permissions, search, multi-rename |
| `main_window_archive.py` | archive pack/extract |
| `main_window_view_modes.py` | mark-by-extension, brief/columns/thumbnail/tree view commands |
| `main_window_semantic.py` | semantic filter / completion |
| `main_window_tool_panels.py` | system status and tool panels |

## What stays in `MainWindow` (and why)
- **Patch targets.** Tests patch these names on `atbcmder.ui.main_window`:
  `VFSSessionCache`, `ArchiveDialog`, `configured_ai_providers`, `DiffViewerDialog`,
  `UniversalViewerDialog`, `EditorDialog`, `ExportConfigDialog`, `vfs_temp_dir`,
  `StreamCopyWorker`, `SemanticSearchWorker`, `QMenu`, `FileOpProgressDialog`,
  `CopyDialog`. Any method that uses one of them stays, so the patches still apply.
  (Patches of attributes such as `QMessageBox.critical` work anywhere, since the class
  object is shared.)
- **Lazy dialog proxies.** `_make_lazy_dialog` rebinds its names in `main_window`'s
  globals. Methods that use those proxies stay.
- **`super()` calls.** Qt event overrides and `__init__`/close handling stay, so
  `super()` resolves exactly as before.
- **Duplicate method names.** `cmd_ToggleBetweenPanels` and `cmd_SetFileProperties`
  are defined twice. The later definition wins. Both copies stay in `MainWindow`, in
  their original order, so the same one still wins. The `active_panel` property also
  stays.

## Decisions
- **Mixins log to `atbcmder.ui.main_window`.** The moved methods keep the logger
  name they had, so log output and filtering don't change. The standalone modules
  use `__name__`, as in PRs 1–3.
- **macOS-only names stay conditional.** `show_quicklook` / `_spotlight_search` exist
  only when `..platform.macos` imports. `main_window` and `main_window_open` import
  them under `if _MACOS_AVAILABLE:`, so importing on Linux/Windows still works. This
  was checked by importing with the macOS module blocked.
- **Annotation-only names use `TYPE_CHECKING`.** `main_window_semantic` imports
  `SemanticSearchWorker` only for type checking, so it never holds its own runtime
  binding of a patched name. `main_window_open` does the same for `EditorWindow`.
- **Re-exports.** `main_window` re-imports every moved module-level name, so
  `from atbcmder.ui.main_window import VFSDownloadWorker / _qt_key_to_pynput /
  _PlatformGlobalHotKeys / ...` keeps working (`_PlatformGlobalHotKeys` and
  `_HAS_PYNPUT` are still served by the module's lazy `__getattr__`).
- **Verified by method-resolution equivalence.** A script compares, for every
  attribute of `MainWindow` (843 of them), the source of the function or property
  that is resolved before and after the split. All are identical. The only
  difference is the `__dict__`/`__weakref__` descriptors that plain mixins add.
  A second check compares the non-blank lines of the old file with those of the
  new files as a multiset. Only headers, imports and docstrings differ.
- **Generated, then hand-checked.** A one-off `ast` script (not committed) did the
  mechanical move. It keeps a method in `MainWindow` if it uses a patch target, a
  lazy dialog proxy, a `main_window`-local helper, `super()`, a dunder name or a
  duplicate name.
- **Only orphaned imports are removed.** Patch-target names are kept even when no longer used.
- **One test path update.** `test_command_registry_misc.py` scrapes
  `add_act("cm_...")` from the file that holds `_init_menu`. It now reads
  `main_window_menus.py`.
- **i18n.** No UI strings were added or changed. The `tr()`/`safe_tr()` calls moved
  verbatim.

## Task list
- [x] Run the baseline full suite on `main`
- [x] Generate the split (module-level modules + mixins) with a one-off script
- [x] Verify method-resolution equivalence (before/after source of every `MainWindow` attribute)
- [x] Remove only the imports the split orphaned (ruff F401 diff), keeping patch targets
- [x] Update the `_init_menu` scrape path in `test_command_registry_misc.py`
- [x] Add `tests/test_main_window_split.py` (re-exports, mixin ownership, patch namespace)
- [x] Full suite: same results as the baseline
