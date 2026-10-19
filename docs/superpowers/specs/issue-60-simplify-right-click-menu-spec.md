# Specification: Simplify File Panel Right-Click Interaction (Issue #60)

## 1. Overview & Problem Statement
Currently, both `FileTableView` (`src/atbcmder/ui/file_panel.py`) and `ThumbnailView` (`src/atbcmder/ui/thumbnail_view.py`) use a legacy Norton Commander right-click interaction model:
1. Right-clicking an item emits `space_pressed.emit(row)`, toggling selection of that file item.
2. A 500ms `_right_click_timer` is started on right press. The context menu is only displayed if the user holds the right mouse button until the timer elapses without moving past the drag threshold or releasing early.

This adds a 500ms delay, feels unresponsive, and contradicts standard modern desktop OS behaviors (macOS Finder, Windows Explorer, Dolphin) where right-clicking immediately displays the context menu without altering multi-selection state or requiring a long-press.

## 2. Requirements & Behavior Contract
1. **No Selection Change**: Right-clicking on an item updates the keyboard cursor (`setCurrentIndex(index)`, `_anchor_row = row`) so the context menu targets that item, but must **NOT** emit `space_pressed` or modify the selection set.
2. **Immediate Menu Display**: Right-clicking anywhere (either on an item or on the background viewport) must immediately invoke the context menu (`window.show_context_menu` or `panel._show_context_menu`) without any delay.
3. **Timer Elimination**: Remove `_right_click_timer`, `_on_right_click_timeout`, and all related timer start/stop/drag-distance logic from `FileTableView` and `ThumbnailView`.
4. **Clean Mouse Event Flow**:
   - In `mousePressEvent`: right-click immediately triggers context menu, accepts the event, and returns.
   - In `mouseMoveEvent`: remove timer-cancellation checks.
   - In `mouseReleaseEvent`: remove timer-cancellation checks.
5. **Test Modernization**:
   - Update tests in `tests/test_file_panel.py` to assert that right-clicking immediately opens the context menu and does not emit `space_pressed`.

## 3. Architecture & Impact Analysis
- **Components Modified**:
  - `src/atbcmder/ui/file_panel.py` (`FileTableView`)
  - `src/atbcmder/ui/thumbnail_view.py` (`ThumbnailView`)
  - `tests/test_file_panel.py`
- **Dependencies & Regression Risk**:
  - Low risk. Existing context menu actions and drag-and-drop operations remain intact.
  - No new external dependencies required.
  - i18n unaffected as no new strings are introduced.
