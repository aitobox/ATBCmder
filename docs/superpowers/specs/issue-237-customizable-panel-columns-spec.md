# Spec: Customizable file panel column visibility and order (Issue #237)

## Goal
Let users choose which secondary file-panel columns (Ext, Size, Modified, Permissions, Owner)
are shown and in which order, from **Options -> File Views -> Columns**. Name stays visible
and pinned at visual index 0.

## Design
- **No model changes.** Logical column indices (`COL_IDX`) stay fixed; the view remaps with
  `QHeaderView.moveSection()` and `QTableView.setColumnHidden()`.
- **`core/panel_columns.py`** (new, pure Python): `CONFIGURABLE_COLUMNS`, `DEFAULT_ORDER`,
  `normalize_order()`, `normalize_visible()`, `load_column_config()`. Normalization drops unknown
  or duplicate keys, appends missing keys in default order, and coerces visibility to bool, so a
  hand-edited or truncated XML can never hide Name or lose a column.
- **Config** (`view` section): `panel_column_order: list[str]`,
  `panel_column_visible: dict[str, bool]`. Dead `columns_left` / `columns_right` removed from
  defaults, the bundled XML templates and the design doc; a load-time migration drops them from
  existing user configs.
- **`FileTableView.apply_column_config()`**: no-op in brief view; otherwise pins Name at visual 0,
  moves sections to the configured order (positions 1..5) and applies visibility. Called in
  `__init__` (inside the `_auto_fitting` guard) and by `set_brief_view(False)`.
  A `sectionMoved` guard keeps Name pinned when the user drags header sections.
  `_on_section_resized` resolves the stretched last column by **visual** order (logical order is
  wrong once columns are reordered).
- **Options UI**: "Columns" group at the top of `FileViewPage`: `QListWidget` with
  `InternalMove` drag-drop, checkable items prefixed with a drag handle (⠿), and a
  "Reset to Defaults" button. Labels reuse the header msgids (`Ext`, `Size`, ...). Full
  `retranslate_ui()` support.
- **Hot reload**: `MainWindow._apply_options_changes()` calls `apply_column_config()` on every
  tab's `table_view` in both panels.

## Edge cases
- Brief view active while options change: config is applied later when brief view is turned off.
- All secondary columns hidden: allowed (Name still shows; it becomes the stretched column).
- Path (flat view) and color-tag columns are not configurable and keep their own visibility logic;
  they stay after the configured columns.
- Corrupt config values (wrong type, unknown keys, duplicates) fall back to defaults.

## Task list
- [x] Task 1: `core/panel_columns.py` normalization helpers + tests
- [x] Task 2: Config defaults, XML templates, legacy-key migration + tests
- [x] Task 3: `FileTableView.apply_column_config()`, brief-view restore, Name pin, stretch fix + tests
- [x] Task 4: Options "Columns" group (drag/check/reset, i18n) + tests
- [x] Task 5: Hot reload in `_apply_options_changes()` + test
- [x] Task 6: i18n catalog sync and translations
- [x] Task 7: Full test suite + ruff; grill-me audit

## Notes
- Header drags by the user reorder secondary columns for that view only (not persisted);
  the configured layout is re-applied on Options OK/Apply and when leaving brief view.
