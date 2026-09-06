<!-- Source: docs/superpowers/specs/2026-07-15-auto-fit-columns-design.md -->

# Auto-Fit File Columns Design

## Problem Description
Currently, ATBCmder automatically sizes file panel columns using an "Average text width × padding" strategy. This can sometimes result in column widths that are too small for the widest file names, or too wide if padding is excessive. The user requested a new mode: automatically fit to the widest file in the column, and to make it the new default.

## Proposed Changes

### 1. Configuration & Migration
- Introduce a new string configuration key: `auto_fit_mode`.
- Valid values: `"max"` (default), `"average"`, `"fixed"`.
- Migrate legacy `auto_fit_columns` (bool) during load:
  - If `True` -> treat as `"max"`.
  - If `False` -> treat as `"fixed"`.

### 2. UI Updates (`src/atbcmder/ui/options/page_fileview.py`)
- Replace `self._autofit_check` (CheckBox) with `self._autofit_mode_combo` (ComboBox).
- Populate with options: "Fixed widths", "Average text width", "Max text width".
- Keep `self._padding_spin` but label it clearly as "Average mode padding factor" to indicate it only applies to the average mode.

### 3. Core Logic (`src/atbcmder/ui/file_panel.py`)
- Update `_apply_column_widths` and `_auto_fit_columns` to read `auto_fit_mode`.
- If `"fixed"`, restore fixed widths.
- If `"max"`, calculate max width for sampled rows, and set column width to `max_width + 20px`.
- If `"average"`, calculate average width and multiply by padding.
- When a user manually resizes a column, it is treated as a temporary action for the current view and does not modify the global `auto_fit_mode` option.


---

