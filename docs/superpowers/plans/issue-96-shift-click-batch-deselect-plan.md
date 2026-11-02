# Implementation Plan: Issue #96 - 支持按住 Shift 点击批量取消选中文件 (Support batch deselecting files with Shift+Click)

## Task 1: Write TDD reproduction tests in `tests/test_file_panel.py` and `tests/test_thumbnail_view.py`
- Add `test_file_table_view_shift_click_batch_deselect` in `tests/test_file_panel.py`.
  - Case A: Items [0..5] exist. Items 1, 2, 3, 4 are selected.
  - User clicks row 1 (anchor becomes 1, which is selected).
  - User Shift+clicks row 3.
  - Assert that rows 1, 2, 3 are deselected (discarded from `selected_indices`), while row 4 remains selected.
  - Case B: Reverse range: User clicks row 4 (selected), Shift+clicks row 2. Assert rows 2, 3, 4 are deselected.
  - Case C: Non-selected anchor: User clicks row 0 (not selected), Shift+clicks row 2. Assert rows 0, 1, 2 are selected.
- Add `test_thumbnail_view_shift_click_batch_deselect` in `tests/test_thumbnail_view.py` (or corresponding test file).
- Run pytest to observe failure on Shift+Click deselect with current code.

## Task 2: Implement `is_selected` method in `src/atbcmder/core/fs_model.py`
- Add `def is_selected(self, row: int) -> bool` to `FileSystemModel`.
- Return `row in self._selected`.

## Task 3: Update `FileTableView.mousePressEvent` in `src/atbcmder/ui/file_panel.py`
- In `FileTableView.mousePressEvent` under `has_shift`:
  - Calculate `src_anchor = m.mapToSource(m.index(anchor, 0)).row() if isinstance(m, QSortFilterProxyModel) else anchor`
  - Compute `target_state = not (src.is_selected(src_anchor) if hasattr(src, "is_selected") else (src_anchor in getattr(src, "_selected", set())))`
  - Call `src.select_range(anchor, row, target_state)`
- Ensure anchor is preserved across subsequent shift clicks.

## Task 4: Update `ThumbnailView` in `src/atbcmder/ui/thumbnail_view.py`
- In `ThumbnailView.mousePressEvent` under `has_shift`:
  - Compute `target_state = not is_anchor_selected`
  - Call `src.select_range(anchor, row, target_state)`
- In `ThumbnailView.keyPressEvent` Shift navigation branches (PageUp/PageDown, Home/End, Arrows):
  - Use `target_state = not is_anchor_selected` for `select_range`.

## Task 5: Verify tests and run full test suite
- Run `PYTHONPATH=src pytest tests/test_file_panel.py -v`
- Run `PYTHONPATH=src pytest tests/test_thumbnail_view.py -v`
- Run full test suite `PYTHONPATH=src pytest tests/`
- Ensure 0 regressions.
