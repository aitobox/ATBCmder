# Implementation Plan: Simplify File Panel Right-Click Interaction (Issue #60)

## Phase 1: Test Modernization (TDD - Red Phase)
- **Target File**: `tests/test_file_panel.py`
- **Actions**:
  1. Refactor `test_file_panel_right_click_timer` into `test_file_panel_right_click_immediate`:
     - Test that right-clicking an item immediately calls `show_context_menu` without waiting.
     - Verify that `space_pressed` is NOT emitted.
  2. Refactor `test_file_panel_right_click_short_press`:
     - Test that short press immediately shows the context menu.
  3. Refactor `test_file_panel_right_click_mouse_move`:
     - Verify right-clicking shows menu immediately, and mouseMoveEvent does not error or alter state.
- **Verification Command**:
  `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py -v` (Expect failure on current codebase).

## Phase 2: Modify `FileTableView` in `src/atbcmder/ui/file_panel.py`
- **Target File**: `src/atbcmder/ui/file_panel.py`
- **Actions**:
  1. Remove `_right_click_timer` initialization in `__init__`.
  2. In `mousePressEvent`, when `event.button() == Qt.MouseButton.RightButton`:
     - If not background click, update `self.setCurrentIndex(index)` and `self._anchor_row = row`. Do NOT emit `self.space_pressed`.
     - Call context menu directly via helper or inline resolution.
     - `event.accept()`, `return`.
  3. In `mouseMoveEvent`, remove timer check and stop.
  4. In `mouseReleaseEvent`, remove timer check and stop.
  5. Remove `_on_right_click_timeout(self)`.
- **Verification Command**:
  `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py -v`

## Phase 3: Modify `ThumbnailView` in `src/atbcmder/ui/thumbnail_view.py`
- **Target File**: `src/atbcmder/ui/thumbnail_view.py`
- **Actions**:
  1. Remove `_right_click_timer` initialization in `__init__`.
  2. In `mousePressEvent`, when `event.button() == Qt.MouseButton.RightButton`:
     - If clicked on item, set current index and anchor row, but do NOT emit `self.space_pressed`.
     - Show context menu immediately (`window.show_context_menu` or `panel._show_context_menu`).
     - If clicked on background, show context menu immediately with `background=True`.
     - `event.accept()`, `return`.
  3. In `mouseMoveEvent`, remove timer check and stop.
  4. In `mouseReleaseEvent`, remove timer check and stop.
  5. Remove `_on_right_click_timeout(self)`.
- **Verification Command**:
  `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_thumbnail_view.py -v` (if exists) or file panel tests.

## Phase 4: Full Test Suite Verification
- **Command**:
  `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
- Ensure all tests pass with zero regressions.
