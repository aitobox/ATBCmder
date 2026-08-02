# Shift+PageUp / Shift+PageDown Batch Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement `Shift+PageUp` and `Shift+PageDown` batch file selection (toggling selection status across page jump ranges) in ATBCmder file panel views.

**Architecture:** Model-level batch range selection method `toggle_range_selection` in `FileSystemModel` that inverts selection for all items in range with a single signal update; view-level key handlers in `FileTableView` and `ThumbnailView` that calculate target page indices via `moveCursor()` and trigger range toggles.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest.

## Global Constraints

- Must type annotate all new methods (`-> None`, `start_row: int`, etc.).
- `..` (parent directory entry) must never be selected or toggled.
- Range selection indices must be clamped within valid bounds `[0, rowCount - 1]`.
- Signal emissions must be batched (single `dataChanged` and `selection_changed` per page jump).

---

### Task 1: Add `toggle_range_selection` to `FileSystemModel`

**Files:**
- Modify: `src/atbcmder/core/fs_model.py`
- Test: `tests/test_fs_model.py`

**Interfaces:**
- Produces: `FileSystemModel.toggle_range_selection(start_row: int, end_row: int) -> None`

- [ ] **Step 1: Write failing tests for `toggle_range_selection`**

Add tests in `tests/test_fs_model.py`:

```python
def test_toggle_range_selection(fs_model, tmp_path):
    # Setup files in tmp_path and load into fs_model
    (tmp_path / "file1.txt").touch()
    (tmp_path / "file2.txt").touch()
    (tmp_path / "file3.txt").touch()
    fs_model.navigate_to(str(tmp_path))

    assert len(fs_model._entries) >= 3
    # Initial selection should be empty
    assert len(fs_model.selected_indices()) == 0

    # Range selection (0 to 2)
    fs_model.toggle_range_selection(0, 2)
    selectable_rows = [i for i, entry in enumerate(fs_model._entries) if entry.name != ".."]
    for row in selectable_rows[:3]:
        assert row in fs_model.selected_indices()

    # Re-toggling same range should deselect them
    fs_model.toggle_range_selection(0, 2)
    assert len(fs_model.selected_indices()) == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -k test_toggle_range_selection`
Expected: FAIL with `AttributeError: 'FileSystemModel' object has no attribute 'toggle_range_selection'`

- [ ] **Step 3: Implement `toggle_range_selection` in `FileSystemModel`**

In `src/atbcmder/core/fs_model.py`, add after `toggle_selection`:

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

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -k test_toggle_range_selection`
Expected: PASS

---

### Task 2: Implement `Shift+PageUp` / `Shift+PageDown` key handling in `FileTableView`

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:521-533`
- Test: `tests/test_file_panel.py`

**Interfaces:**
- Consumes: `FileSystemModel.toggle_range_selection(start_row: int, end_row: int)`

- [ ] **Step 1: Write test for Shift+PageUp/PageDown in FileTableView**

Add unit test in `tests/test_file_panel.py`:

```python
def test_file_table_view_shift_page_down(qtbot, tmp_path):
    # Test Shift+PageDown in FileTableView
    from PySide6.QtCore import Qt, QKeyEvent
    from PySide6.QtWidgets import QApplication
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.file_panel import FileTableView

    for i in range(20):
        (tmp_path / f"test_file_{i:02d}.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))

    table = FileTableView(model)
    table.resize(400, 300)
    table.show()
    qtbot.addWidget(table)

    table.setCurrentIndex(model.index(0, 0))

    # Press Shift+PageDown
    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.ShiftModifier)
    table.keyPressEvent(event)

    assert len(model.selected_indices()) > 1
```

- [ ] **Step 2: Run test to verify it fails or does not toggle selection**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py -k test_file_table_view_shift_page_down`
Expected: FAIL (selection count is 0 because Shift+PageDown is not handled)

- [ ] **Step 3: Modify `keyPressEvent` in `FileTableView`**

In `src/atbcmder/ui/file_panel.py`, in `FileTableView.keyPressEvent`:

Add right after the `Shift+Down / Shift+Up` block:

```python
        # Shift+PageDown / Shift+PageUp: batch toggle selection across page range
        if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and (mods & shift):
            if row < 0 and self.model().rowCount() > 0:
                row = 0
            if row >= 0:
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
                        target_row = max(0, row - page_step)
                    else:
                        target_row = min(self.model().rowCount() - 1, row + page_step)

                m = self.model()
                from PySide6.QtCore import QSortFilterProxyModel
                src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                if hasattr(src, "toggle_range_selection"):
                    src.toggle_range_selection(row, target_row)

                self.setCurrentIndex(self.model().index(target_row, 0))
            event.accept()
            return
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py -k test_file_table_view_shift_page_down`
Expected: PASS

---

### Task 3: Implement `Shift+PageUp` / `Shift+PageDown` key handling in `ThumbnailView`

**Files:**
- Modify: `src/atbcmder/ui/thumbnail_view.py:184-195`
- Test: `tests/test_thumbnail_view.py`

**Interfaces:**
- Consumes: `FileSystemModel.toggle_range_selection(start_row: int, end_row: int)`

- [ ] **Step 1: Write test for Shift+PageUp/PageDown in ThumbnailView**

Add unit test in `tests/test_thumbnail_view.py`:

```python
def test_thumbnail_view_shift_page_down(qtbot, tmp_path):
    from PySide6.QtCore import Qt, QKeyEvent
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.thumbnail_view import ThumbnailView

    for i in range(20):
        (tmp_path / f"thumb_file_{i:02d}.jpg").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))

    thumb = ThumbnailView(model)
    thumb.resize(400, 300)
    thumb.show()
    qtbot.addWidget(thumb)

    thumb.setCurrentIndex(model.index(0, 0))

    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.ShiftModifier)
    thumb.keyPressEvent(event)

    assert len(model.selected_indices()) > 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_thumbnail_view.py -k test_thumbnail_view_shift_page_down`
Expected: FAIL

- [ ] **Step 3: Modify `keyPressEvent` in `ThumbnailView`**

In `src/atbcmder/ui/thumbnail_view.py`, update `keyPressEvent` to handle `Shift+PageUp` and `Shift+PageDown` similarly to `FileTableView`:

```python
        # Shift+PageDown / Shift+PageUp: batch toggle selection across page range
        if event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            if row < 0 and self.model().rowCount() > 0:
                row = 0
            if row >= 0:
                action = (
                    QAbstractItemView.CursorAction.MovePageUp
                    if event.key() == Qt.Key.Key_PageUp
                    else QAbstractItemView.CursorAction.MovePageDown
                )
                target_index = self.moveCursor(action, event.modifiers())
                if target_index.isValid():
                    target_row = target_index.row()
                else:
                    page_step = max(1, self.verticalScrollBar().pageStep())
                    if event.key() == Qt.Key.Key_PageUp:
                        target_row = max(0, row - page_step)
                    else:
                        target_row = min(self.model().rowCount() - 1, row + page_step)

                m = self.model()
                from PySide6.QtCore import QSortFilterProxyModel
                src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                if hasattr(src, "toggle_range_selection"):
                    src.toggle_range_selection(row, target_row)

                self.setCurrentIndex(self.model().index(target_row, 0))
            event.accept()
            return
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_thumbnail_view.py -k test_thumbnail_view_shift_page_down`
Expected: PASS

- [ ] **Step 5: Run full pytest test suite to ensure zero regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: ALL PASS
