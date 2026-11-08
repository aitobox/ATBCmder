# Spec: Issue #181 — "Show All Files" / "Show Custom Files..." (Show menu)

## Goal
Add Total Commander-style view filters to the **Show** menu:
- `cm_SrcAllFiles` — *Show All Files* (`Ctrl+F10`, i.e. ⌘F10 on macOS): clear every view filter
  (custom file mask and quick filter) on the active panel.
- `cm_SrcUserDef` — *Show Custom Files...* (`Ctrl+F11`, ⌘F11): ask for a mask list such as
  `*.exe, *.xls, *.doc` or `*.py;*.md` and show only matching files.

## Design decisions (autonomous, >= 90% confidence)
- **Separate mask layer in `FileSystemModel`** (`set_file_mask()` / `file_mask`), applied in
  `_apply_filter()` *before* the quick filter. Reusing the quick-filter text was rejected: it
  rewrites `*.py` to `*.py*` (matches `.pyc`) and hides directories, and the quick-filter overlay
  would overwrite or clear it.
- **Exact glob semantics**: masks split on `;` / `,`, trimmed, case-insensitive (`casefold`).
  `*.*` means "all files" (TC/DOS convention, matches extensionless names too). An empty mask,
  `*` or `*.*` alone clears the mask.
- **Directories and `..` are always shown** (TC behaviour) so the user can keep navigating while
  the mask is active.
- **Scope**: the mask belongs to the tab's model, so it survives directory changes in that tab
  (every load path goes through `_apply_filter`) and is independent per tab.
- **Selection / cursor**: same identity-based remapping as the quick filter; the cursor stays on
  the previously active entry when it is still visible.
- **Prefill**: dialog prefilled with the active mask, else last-used mask (`view.custom_file_mask`
  in config), else `*.*`.
- **Indicator**: a right-aligned panel status label `Mask: <mask>` (translated), refreshed on tab
  change and on mask change; hidden when no mask is active.
- **Cancel / invalid input**: cancelling the dialog changes nothing; whitespace-only input clears.

## Task list
- [x] Task 1: Mask parsing/matching helpers in `core/quick_search.py`
- [x] Task 2: `FileSystemModel.set_file_mask()` + mask layer in `_apply_filter()` (keeps selection/cursor)
- [x] Task 3: Panel API `set_file_mask()` / `show_all_files()` + `Mask:` status indicator
- [x] Task 4: Commands `cm_SrcAllFiles` (Ctrl+F10) / `cm_SrcUserDef` (Ctrl+F11): registry, handlers, Show menu, hotkey names, test config
- [x] Task 5: i18n for menu items, dialog, indicator in .pot + all locales (.mo recompiled)
- [x] Task 6: Tests (`tests/test_show_custom_files.py`) + full suite pass
- [x] Task 7: grill-me audit

## Audit notes
- Full suite: 3980 passed, 4 skipped. New tests: `tests/test_show_custom_files.py` (19).
- Search-result tabs drop the mask (as they already drop the quick filter), so a later quick
  filter cannot silently re-apply a hidden mask.
- Not persisted across sessions (per-tab runtime state); only the last-used mask text is saved.
- VFS (fsspec) tabs without mask support show a status message instead of failing.
