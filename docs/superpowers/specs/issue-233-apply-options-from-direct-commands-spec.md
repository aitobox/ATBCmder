# Issue #233 — Apply options opened from direct commands; dead option controls

## Problem
- `cmd_ConfigHotKeys`, `cmd_ConfigPlugins`, `cmd_ConfigFolderTabs`, `cmd_ConfigFavoriteTabs`,
  `cmd_ConfigArchivers` and `cmd_WorkWithDirectoryHotlist` build their own `OptionsDialog` and
  never call `_apply_options_changes()` after OK. They also skip the global-hotkey pause that
  `cmd_Options` does.
- Packer page: external program paths, "Encrypt archive header" and "Repeat password" are
  saved but never read. Archives are packed by the built-in engine (`core/archive_drivers.py`),
  and the pack dialog only offers ZIP passwords with a single field.
- Directory Hotlist page: the seven "Other options" keys are saved but nothing reads them.
- Favorite Tabs page: "Add..." calls `self.window()`, which is the dialog, so nothing happens.
  Drag-reorder never marks the page dirty. Rename and Delete write to disk immediately, so
  Cancel cannot undo them. Top-level items accept drops, so a set can be dropped inside another
  set and is then lost on save.

## Design
1. Route every direct entry point through `cmd_Options(page_title)`. One code path: hotkey
   pause, apply on OK, hotkey resume.
2. Packer: disable the "External Archive Programs" group and the two password checkboxes, with a
   translated tooltip saying why. Keys and defaults stay so configs round-trip. Wiring them up
   would mean a new external-tool backend, which is out of scope.
3. Hotlist: disable the "Other options" group with a translated tooltip. The editor list keeps
   working.
4. Favorite Tabs: stage all edits in the tree. Each top-level item carries its
   `FavoriteTabSet` and its original name. Rename and Delete only change the tree. "Add..."
   captures both panels' tabs from the main window (`dialog.parent()`) through a shared helper
   `MainWindow._capture_favorite_tabs()`. Model row insert/remove/move marks the page dirty.
   Top-level items are no longer drop targets. `save_settings` writes the ordered sets with the
   new public `FavoriteTabsManager.save_sets()`, then remaps `last_loaded` (renamed → new name,
   deleted → "").

## Edge cases
- Rename to a duplicate or blank name → warning, no change.
- Add with a name that already exists in the staged tree → overwrite confirmation and the
  staged item is replaced.
- Add when the page is hosted without a main window (unit tests, standalone) → button disabled.
- Cancel after staged edits → the file is untouched.

## Task list
- [x] Task 1: Route direct options commands through `cmd_Options`
- [x] Task 2: Disable unwired Packer and Hotlist controls with translated tooltips
- [x] Task 3: Favorite Tabs staging (add/rename/delete/reorder take effect on OK only)
- [x] Task 4: Regression tests in `tests/codereview/20261114_issue233/`
- [x] Task 5: i18n catalog sync and translations
- [x] Task 6: Full test suite + ruff
