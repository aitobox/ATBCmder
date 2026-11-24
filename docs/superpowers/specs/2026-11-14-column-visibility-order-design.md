# Design: Panel Column Visibility & Order Configuration

**Date:** 2026-11-14  
**Status:** Draft — pending builder check  

---

## Intent & Why

The file panel currently shows a fixed set of columns (Name, Ext, Size, Modified, Permissions, Owner) with a fixed order. Users working in different contexts want to trim the display to what matters — e.g. hide Permissions and Owner on a local home directory, or reorder Ext before Size. This design adds a global per-column show/hide toggle and drag-to-reorder control in Configuration → File Views.

---

## Goals

- Let the user choose which of the 5 configurable columns (Ext, Size, Modified, Permissions, Owner) are visible.
- Let the user drag them into any display order.
- Settings are **global** — both left and right panels use the same configuration.
- Changes take effect immediately after OK/Apply without restarting the app.
- Name column is always first and always visible (not configurable).

## Non-Goals

- Per-panel or per-tab column configurations.
- Making the `path` column (flat-view only) or `color_tag` column (macOS, auto-managed) user-configurable here — they have their own visibility logic.
- Changing the internal model column indices stored in `fs_entry.COLUMNS` / `COL_IDX`.

## Anti-Goals

- Do NOT reorganize the model layer (`fs_model.py`'s sort branches, `data()`, etc.) — that is very high risk for little gain.
- Do NOT break the existing `set_brief_view` (brief/full toggle) or `color_tag_column_visibility_changed` signal wiring.

---

## Approaches Considered

### A — View-layer remapping (chosen)
Keep model column indices fixed (0–7). Use Qt's native `QHeaderView.moveSection()` for logical order and `setColumnHidden()` for visibility. Store a canonical ordered list of column keys in Config. Apply on startup and after save.

**Trade-offs:** No model changes needed. Very safe. Relies on Qt's internal logical/visual section mapping, which the existing code already has `setSectionsMovable(True)` for.

### B — Model-layer dynamic columns
Make `columnCount()` and `headerData()` dynamic. Requires touching all sort branches, all `data()` column checks, all `COL_IDX["x"]` usages in both `fs_model.py` and `file_table_view.py`. Very high risk.

**Why rejected:** Huge refactor with no UX benefit over approach A.

**Chosen: A.**

---

## Design

### Config keys (under section `"view"`)

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `panel_column_order` | `list[str]` | `["ext","size","modified","permissions","owner"]` | Canonical order of configurable columns (Name always first, path/color_tag excluded) |
| `panel_column_visible` | `dict[str,bool]` | `{"ext":true,"size":true,"modified":true,"permissions":true,"owner":true}` | Per-column visibility flag |

Both keys live in the existing `"view"` config section. `Config.get()` / `Config.set()` already handle list and dict types.

### UI: `page_fileview.py` — new "Columns" group

Add a new `QGroupBox` titled **"Columns"** at the top of the File Views page. Inside:

```
[ Columns ]
  ⠿  ☑  Ext
  ⠿  ☑  Size
  ⠿  ☑  Modified
  ⠿  ☐  Permissions
  ⠿  ☐  Owner
```

Implementation: a `QListWidget` with `DragDropMode.InternalMove` and `QtCore.Qt.ItemFlag.ItemIsUserCheckable`. Each item stores the column key as `item.data(Qt.ItemDataRole.UserRole)`. A drag handle icon (⠿ or similar) is painted as the item's decoration.

Ordering within the list = display order of columns in the panel (left to right, after Name).

**Load:** populate from `panel_column_order` + `panel_column_visible`.  
**Save:** iterate list items in current order → write both keys back to Config.

### `file_table_view.py` — new `apply_column_config()`

Add a public method:

```python
def apply_column_config(self) -> None:
    """Apply column visibility and order from Config. Called on init and after settings save."""
    cfg = Config()
    order: list[str] = cfg.get("view", "panel_column_order",
                               default=["ext","size","modified","permissions","owner"])
    visible: dict[str, bool] = cfg.get("view", "panel_column_visible",
                                       default={k: True for k in order})

    header = self.horizontalHeader()
    # Build target logical→visual mapping via moveSection
    # Name (logical 0) stays at visual 0 — always.
    # Configurable columns occupy visuals 1..N in the user's chosen order.
    visual_slot = 1
    for col_key in order:
        logical = COL_IDX.get(col_key)
        if logical is None:
            continue
        # Move this logical column to the next visual slot
        current_visual = header.visualIndex(logical)
        if current_visual != visual_slot:
            header.moveSection(current_visual, visual_slot)
        # Visibility
        self.setColumnHidden(logical, not visible.get(col_key, True))
        visual_slot += 1

    # path (6) and color_tag (7) remain after the user columns; keep existing logic
    self._apply_column_widths()
```

**Brief-view interaction**: `set_brief_view()` currently hides cols 1–5 when brief is on. It already skips `path` and `color_tag`. It should continue to work as-is — when brief view is on, all secondary columns hide regardless of the config (brief = Name-only view).

**Init**: call `apply_column_config()` at the end of `__init__`, after the existing `_apply_column_widths()` call.

### `main_window_file_commands.py` — hook into `_apply_options_changes()`

In the existing loop over `panel.tabs`, add a call to `tab.table_view.apply_column_config()` alongside the existing color-tag and width refresh calls.

---

## Files Affected

| File | Change |
|------|--------|
| `src/atbcmder/ui/options/page_fileview.py` | Add "Columns" `QGroupBox` with draggable checkable `QListWidget`; wire `load_settings` / `save_settings` |
| `src/atbcmder/ui/file_table_view.py` | Add `apply_column_config()`; call it from `__init__` |
| `src/atbcmder/ui/main_window_file_commands.py` | Call `apply_column_config()` in `_apply_options_changes()` loop |
| `src/atbcmder/core/config.py` | Add two new default keys to the `"view"` section defaults |
| `tests/test_file_table_view.py` *(new or extend existing)* | Test `apply_column_config` with mocked Config values |

---

## Resolved Decisions (from builder check)

### 1. Dead `columns_left` / `columns_right` keys

Confirmed dead: no Python code anywhere in `src/` reads these keys. They exist only as defaults in `config.py` and `default_config.xml` / `test_config.xml`. The builder MUST:
- Remove `"columns_left"` and `"columns_right"` from the `"view"` defaults dict in `config.py`.
- Remove the corresponding XML blocks from `default_config.xml` and `test_config.xml`.
- Add the new global `panel_column_order` and `panel_column_visible` keys in their place.

No migration logic needed — these keys were never read by any live code.

### 2. `apply_column_config()` vs `set_brief_view()` interaction

Rule: **brief view wins**. `apply_column_config()` MUST check `self._brief_view` and return early (do nothing) when brief view is active. When brief view is turned OFF, `set_brief_view(False)` MUST call `apply_column_config()` after un-hiding columns, so the user's column config is restored correctly.

Concretely:

```python
def apply_column_config(self) -> None:
    if self._brief_view:   # brief view overrides everything — bail
        return
    ...  # rest of the implementation

def set_brief_view(self, enabled: bool) -> None:
    self._brief_view = enabled
    if enabled:
        # hide all secondary columns (existing logic)
        ...
    else:
        # restore user's column config
        self.apply_column_config()
    self._apply_column_widths()
```

### 3. Scope of `apply_column_config()` in `_apply_options_changes()`

Call it on **every** `tab.table_view` in the all-tabs loop (same scope as the color-tag and sort refresh calls), NOT just on the current view. Background tabs must be updated immediately so their layout is correct when the user switches to them.

Insert alongside the color-tag call inside the `if hasattr(tab, 'table_view') and tab.table_view:` block.

---

## Open Questions Left to Builder

- Drag handle icon: use a Unicode braille char (⠿) or a small SVG resource? Builder's call.
- Whether to add a "Reset to defaults" button in the Columns group — left to builder, recommended YES.
- Exact `QListWidget` item height / styling — builder matches existing page_fileview style.
- i18n: column display names (`tr("Ext")`, `tr("Size")`, etc.) must use the same translation keys as `fs_model.headerData()`.
