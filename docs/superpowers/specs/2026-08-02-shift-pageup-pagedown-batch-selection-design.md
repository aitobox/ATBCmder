# Design Spec: Shift+PageUp / Shift+PageDown Batch File Selection

Date: 2026-08-02
Topic: `shift-pageup-pagedown-batch-selection`

## Overview

In ATBCmder, users selecting multiple files in file panel views want a quick keyboard shortcut to batch toggle selections across page jumps using `Shift+PageUp` and `Shift+PageDown`.

## Design & Architecture

### Selection Semantics
- **Toggle Mode**: Matches existing `Shift+Up` / `Shift+Down` behavior in `ATBCmder`. When `Shift+PageUp` or `Shift+PageDown` is pressed, all selectable files between the initial cursor position (`start_row`) and the page destination position (`target_row`), inclusive, will have their selection status inverted (toggled).
- Parent directory entry `..` is automatically skipped from selection.

### Data Flow
1. User presses `Shift+PageUp` or `Shift+PageDown` in `FileTableView` or `ThumbnailView`.
2. View intercept in `keyPressEvent`:
   - Retrieves `start_row = self.currentIndex().row()`.
   - Computes `target_row` via `self.moveCursor(CursorAction.MovePageUp/MovePageDown, mods)` with fallback to `verticalScrollBar().pageStep()`.
   - Calls `model.toggle_range_selection(start_row, target_row)` on `FileSystemModel` (unwrapping proxy model if needed).
   - Updates view active cursor position `self.setCurrentIndex(model.index(target_row, 0))`.
3. `FileSystemModel.toggle_range_selection`:
   - Clamps range to valid indices `[0, len(_entries) - 1]`.
   - Inverts membership in `self._selected` set for each row in range (skipping `..`).
   - Emits a single `dataChanged(min_row, max_row)` signal.
   - Emits `selection_changed` signal.

## Component Modifications

### 1. `src/atbcmder/core/fs_model.py`
Add method `toggle_range_selection(self, start_row: int, end_row: int) -> None`:
```python
def toggle_range_selection(self, start_row: int, end_row: int) -> None:
    """Toggle selection for all entries between start_row and end_row inclusive."""
    if not self._entries:
        return
    min_row = max(0, min(start_row, end_row))
    max_row = min(len(self._entries) - 1, max(start_row, end_row))
    if min_row > max_row:
        return

    for row in range(min_row, max_row + 1):
        if self._entries[row].name == "..":
            continue
        if row in self._selected:
            self._selected.discard(row)
        else:
            self._selected.add(row)

    self.dataChanged.emit(
        self.index(min_row, 0),
        self.index(max_row, NUM_COLS - 1),
    )
    self._emit_selection_changed()
```

### 2. `src/atbcmder/ui/file_panel.py`
In `FileTableView.keyPressEvent(self, event: QKeyEvent)`:
Intercept `Qt.Key.Key_PageUp` / `Qt.Key.Key_PageDown` with `ShiftModifier`:
```python
if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and (mods & shift):
    start_row = self.currentIndex().row()
    if start_row < 0 and self.model().rowCount() > 0:
        start_row = 0
    if start_row >= 0:
        action = (
            QAbstractItemView.CursorAction.MovePageUp
            if key == Qt.Key.Key_PageUp
            else QAbstractItemView.CursorAction.MovePageDown
        )
        target_index = self.moveCursor(action, mods)
        if target_index.isValid():
            target_row = target_index.row()
        else:
            page_step = max(1, self.verticalScrollBar().pageStep())
            if key == Qt.Key.Key_PageUp:
                target_row = max(0, start_row - page_step)
            else:
                target_row = min(self.model().rowCount() - 1, start_row + page_step)
        
        m = self.model()
        from PySide6.QtCore import QSortFilterProxyModel
        src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
        if hasattr(src, "toggle_range_selection"):
            src.toggle_range_selection(start_row, target_row)
        
        self.setCurrentIndex(self.model().index(target_row, 0))
    event.accept()
    return
```

### 3. `src/atbcmder/ui/thumbnail_view.py`
Add corresponding `Shift+PageUp` / `Shift+PageDown` handler in `ThumbnailView.keyPressEvent`.

## Edge Cases & Safety

- `..` parent directory protection.
- Clamping indices within bounds `[0, rowCount - 1]`.
- Proxy model unwrap for `QSortFilterProxyModel`.
- Single batch signal emission preventing UI stutter.

## Testing Strategy
- Unit tests in `tests/test_fs_model.py` to verify `toggle_range_selection` with range bounds, parent dir skipping, and single signal emission.
- Manual GUI verification for keyboard responsiveness and cursor positioning.
