# Spec: Issue #96 - 支持按住 Shift 点击批量取消选中文件 (Support batch deselecting files with Shift+Click)

## 1. Overview
In ATBCmder's file panels (`FileTableView` and `ThumbnailView`), Shift+Click allows continuous range selection. Currently, `mousePressEvent` hardcodes `src.select_range(anchor, row, True)`. When an already selected range needs to be batch-deselected via Shift+Click, the operation fails because it can only select, never deselect.

Following Double Commander's original Pascal implementation (`.doublecmd/src/fileviews/uorderedfileview.pas`: `UpdateRangeSelectionState`), the range selection target state is dynamically determined by inverting the current selection state of the starting anchor file (`NewSelectionState := not FFiles[FRangeSelectionStartIndex].Selected`):
- When the anchor item is NOT selected: Shift+Click range operation sets `selected = True` (batch select).
- When the anchor item IS selected: Shift+Click range operation sets `selected = False` (batch deselect).

## 2. Architecture & Design Decisions

### 2.1 FileSystemModel helper method
Add an explicit method on `FileSystemModel`:
```python
def is_selected(self, row: int) -> bool:
    """Return True if row is currently selected."""
    return row in self._selected
```
This provides a clean, well-typed interface for querying row selection without depending directly on private attributes.

### 2.2 FileTableView Interaction Logic (`src/atbcmder/ui/file_panel.py`)
In `FileTableView.mousePressEvent`:
When `has_shift` is True:
1. Retrieve `anchor = getattr(self, "_anchor_row", -1)`. If `anchor < 0`, default to `row` and set `self._anchor_row = anchor`.
2. Access `src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m`.
3. Map `anchor` to source row if a proxy model is present:
   `src_anchor = m.mapToSource(m.index(anchor, 0)).row() if isinstance(m, QSortFilterProxyModel) else anchor`
4. Determine target selection state:
   ```python
   is_anchor_selected = (
       src.is_selected(src_anchor)
       if hasattr(src, "is_selected")
       else (src_anchor in getattr(src, "_selected", set()))
   )
   target_state = not is_anchor_selected
   ```
5. Call `src.select_range(anchor, row, target_state)`.
6. Update current index to `index` and accept event.

### 2.3 ThumbnailView Interaction Logic (`src/atbcmder/ui/thumbnail_view.py`)
In `ThumbnailView.mousePressEvent`:
Apply identical target state logic:
1. Determine `anchor = getattr(self, "_anchor_row", -1)` (default to `currentIndex().row()` or `row`).
2. Query `src_anchor` selection state:
   `is_anchor_selected = src.is_selected(src_anchor) ...`
   `target_state = not is_anchor_selected`
3. Call `src.select_range(anchor, row, target_state)`.
Also update `ThumbnailView.keyPressEvent` Shift-navigation branches (PageUp/PageDown, Home/End, Arrows) to use `target_state = not is_anchor_selected` instead of hardcoded `True`.

### 2.4 Edge Cases & Guardrails
- **Parent directory `..`**: `select_range` already skips entries where `name == ".."`. `..` is never in `_selected`.
- **Top-down vs bottom-up**: `select_range` uses `min(start_row, end_row)` and `max(start_row, end_row)` so reverse ranges work identically.
- **Empty models or invalid indices**: Clamped by `max(0, min(...))` and `min(len(entries) - 1, max(...))`.

## 3. Test Plan
In `tests/test_file_panel.py`:
- Add `test_file_table_view_shift_click_batch_deselect`:
  1. Populate 6 test files.
  2. Select all items [0..5] or select a subset [1..4].
  3. Set anchor to row 1 (which is selected).
  4. Perform Shift+Click on row 3.
  5. Verify rows 1, 2, 3 are now deselected (removed from `model.selected_indices`).
  6. Verify reverse range: select [1..4], anchor at row 4, Shift+Click on row 2, verify rows 2, 3, 4 are deselected.
  7. Verify non-selected anchor still selects range [1..3].
- In `tests/test_thumbnail_view.py`:
  - Add test verifying Shift+Click batch deselect in thumbnail view.
