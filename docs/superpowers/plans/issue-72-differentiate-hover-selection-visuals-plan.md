# Implementation Plan: Issue #72 - Differentiate File Panel Mouse Hover vs Selection Visuals

## Task 1: Write Unit Tests (TDD - Test First)
**File**: `tests/test_file_panel_hover.py`
**Actions**:
1. Create `test_file_panel_hover.py` with comprehensive unit tests:
   - `test_file_table_view_hover_tracking_mouse_move`:
     - Test that moving mouse over row 1 updates `view._hovered_row` to 1.
     - Moving to row 2 updates `view._hovered_row` to 2.
     - Moving to empty space updates `view._hovered_row` to -1.
   - `test_file_table_view_leave_event_clears_hover`:
     - Test that `leaveEvent` resets `view._hovered_row` to -1.
   - `test_file_table_view_model_reset_clears_hover`:
     - Test that model reload or reset resets `view._hovered_row` to -1.
   - `test_file_table_view_update_row_viewport_bounds`:
     - Test `_update_row_viewport` executes cleanly for valid row, negative row, and out-of-range row.
   - `test_mac_file_item_delegate_paint_hover_unselected`:
     - Test `MacFileItemDelegate.paint` when row is hovered and unselected:
       - Renders neutral background without blue tone.
       - Clears `State_MouseOver` from option.
   - `test_mac_file_item_delegate_paint_hover_selected`:
     - Test `MacFileItemDelegate.paint` when row is marked/selected and hovered:
       - Preserves marked blue background and border with subtle brightness boost.
   - `test_thumbnail_item_delegate_paint_hover_unselected`:
     - Test `ThumbnailItemDelegate.paint` when item has `State_MouseOver` and is unselected:
       - Renders neutral micro-translucent background with soft 1px border.
   - `test_thumbnail_item_delegate_paint_hover_selected`:
     - Test `ThumbnailItemDelegate.paint` when item has `State_MouseOver` and is selected:
       - Renders blue background with checkmark badge and subtle brightness boost.
   - `test_thumbnail_view_mouse_tracking_and_leave_event`:
     - Verify `ThumbnailView` has mouse tracking enabled and `leaveEvent` triggers viewport update.

## Task 2: Implement FileTableView Hover Tracking
**File**: `src/atbcmder/ui/file_panel.py`
**Actions**:
1. In `FileTableView.__init__`:
   - Initialize `self._hovered_row = -1`.
   - Set `self.setMouseTracking(True)` and `self.viewport().setMouseTracking(True)`.
   - Wire `self.verticalScrollBar().valueChanged.connect(self._on_scroll_update_hover)`.
2. Implement `_update_row_viewport(self, row: int) -> None`:
   - Safely query `y = self.rowViewportPosition(row)` and `h = self.rowHeight(row)`.
   - Call `self.viewport().update(0, y, self.viewport().width(), h)`.
3. Update `mouseMoveEvent(self, event)`:
   - When `not self._rubberband_active`:
     - Compute `new_row = self.rowAt(pos.y())`.
     - If `new_row != self._hovered_row`:
       - Repaint old row and new row.
       - Update `self._hovered_row = new_row`.
   - When `self._rubberband_active`:
     - If `self._hovered_row != -1`:
       - Repaint old row and set `self._hovered_row = -1`.
4. Implement `leaveEvent(self, event)`:
   - If `self._hovered_row != -1`:
     - Repaint old row and set `self._hovered_row = -1`.
   - Call `super().leaveEvent(event)`.
5. Implement `_on_scroll_update_hover(self, *_) -> None`:
   - If mouse is within viewport, update `_hovered_row` according to `rowAt(cursor_pos.y())`.
6. In `_on_model_reset(self)`:
   - Set `self._hovered_row = -1`.

## Task 3: Implement MacFileItemDelegate Visual Hierarchy & Clear State_MouseOver
**File**: `src/atbcmder/ui/delegates.py`
**Actions**:
1. In `MacFileItemDelegate.paint`:
   - Resolve `is_hovered`:
     - `view = option.widget`
     - `hovered_row = getattr(view, "_hovered_row", -1) if view else -1`
     - `is_hovered = (row == hovered_row) if hovered_row >= 0 else False`
   - For `is_highlighted and is_focused`:
     - If `is_hovered`, use brightness-boosted `#0A6DE0` (marked light) / `#0A60CC` (marked dark) / `#1A87FF` (active light) / `#2491FF` (active dark).
     - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver`.
   - For `is_highlighted and not is_focused`:
     - If `is_hovered`, use brightness-boosted `#C4D8EE` (marked light) / `#253D5C` (marked dark) / `#D9DFE8` (cursor light) / `#353E4C` (cursor dark).
     - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver`.
   - For `is_marked`:
     - If `is_hovered`, use brightness-boosted `#D0E2F4` (light) / `#223B5A` (dark).
     - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver`.
   - For `is_hovered and not is_marked and not is_highlighted`:
     - Fill cell rect with neutral micro-translucent background:
       `QColor(255, 255, 255, 12)` in dark mode, `QColor(0, 0, 0, 9)` in light mode.
     - Draw 1px subtle top and bottom borders:
       `QColor(255, 255, 255, 25)` in dark mode, `QColor(0, 0, 0, 20)` in light mode.
     - Draw left border on column 0, right border on last column.
     - Clear `opt.state &= ~QStyle.StateFlag.State_Selected`.
     - Clear `opt.state &= ~QStyle.StateFlag.State_HasFocus`.
     - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver`.
     - Clear `opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)`.
     - Call `super().paint()`.
   - For default unhovered row:
     - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver`.
     - Clear `opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)`.
     - Call `super().paint()`.

## Task 4: Polish ThumbnailView & ThumbnailItemDelegate
**Files**: `src/atbcmder/ui/thumbnail_view.py`, `src/atbcmder/ui/delegates.py`
**Actions**:
1. In `ThumbnailView.__init__`:
   - Enable mouse tracking on self and viewport.
2. In `ThumbnailView`:
   - Implement `leaveEvent`: call `self.viewport().update()` and `super().leaveEvent(event)`.
3. In `ThumbnailItemDelegate.paint`:
   - For `is_selected`:
     - Check `is_hovered = bool(opt.state & QStyle.StateFlag.State_MouseOver)`.
     - If hovered, brighten background and border.
   - For `not is_selected and bool(opt.state & QStyle.StateFlag.State_MouseOver)`:
     - Draw neutral micro-translucent background + 1px soft grey border.
     - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver`.

## Task 5: Update ThemeManager Stylesheets
**File**: `src/atbcmder/core/theme_manager.py`
**Actions**:
1. Change light mode `QTableView::item:hover, QTableWidget::item:hover` from `#EEF5FD` to `rgba(0, 0, 0, 0.04)`.
2. Change dark mode `QTableView::item:hover, QTableWidget::item:hover` to `rgba(255, 255, 255, 0.05)`.

## Task 6: Run Tests & Verification
**Command**: `PYTHONPATH=src ./.atb_env/bin/pytest tests/test_file_panel_hover.py tests/test_thumbnail_view.py tests/test_file_panel.py -v`
**Actions**:
1. Ensure all new and existing tests pass.
