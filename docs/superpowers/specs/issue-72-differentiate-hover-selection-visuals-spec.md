# Technical Specification: Issue #72 - Differentiate File Panel Mouse Hover vs Selection Visuals

## 1. Overview & Objective
In ATBCmder's file panel views (`FileTableView` in columns/detail mode and `ThumbnailView` in grid mode), mouse hover highlights currently conflict with marked/selected files (`is_marked`) and inactive focus cursor rows (`is_active_row and not is_focused`).

### Problems Identified:
1. **Hue Collision (同色系混淆)**: In light mode, global stylesheet `QTableView::item:hover` uses light blue (`#EEF5FD`). Selected files (`is_marked`) use `#DCEAF8`, and inactive selected/cursor rows use `#D0E0F2` / `#E4E9F0`. All share a light blue/cool grey palette, making hover look identical to file selection.
2. **Cell-Level Hover Fragmentation (单元格悬停割裂感)**: `FileTableView` previously relied on Qt stylesheet item hover, which only highlighted the individual cell under the cursor rather than the full row. In addition, `MacFileItemDelegate` let `State_MouseOver` fall through to base delegate painting, leaking stylesheet blue backgrounds.
3. **Cross-View Inconsistency**: `ThumbnailView` lacked clear visual separation between hovered cards and selected cards, and lacked full hover tracking cleanup on mouse leave.

### Solution:
Establish a clean **4-Level Visual Hierarchy** across both `FileTableView` and `ThumbnailView`:
1. **Active Cursor Row** (`is_active_row and is_focused`): Vibrant macOS system blue (`#007AFF` / `#0A84FF`), solid border, white text.
2. **Marked / Selected Row** (`is_marked` or `is_selected`): Dedicated selection blue (`#DCEAF8` / `#1A2F47`), solid border, blue accent text.
3. **Inactive Cursor Row** (`is_active_row and not is_focused`): Cool grey (`#E4E9F0` / `#2C3440`), grey border, normal text.
4. **Mouse Hover Preview** (`is_hovered and not selected`): **Neutral micro-translucent background** (Light: `rgba(0, 0, 0, 0.035)` / `#F5F5F7`; Dark: `rgba(255, 255, 255, 0.045)` / `#262629`), **1px soft border** (`rgba(0, 0, 0, 0.08)` / `rgba(255, 255, 255, 0.10)`), **zero blue tint**, and original text color preserved.
5. **Hover on Selected / Cursor**: Retain existing blue selection/cursor borders and text styling, while subtly boosting background brightness (+10%) to provide positive pointer feedback without degrading selection state.

---

## 2. Visual Hierarchy Specification

| State | Light Theme | Dark Theme | Border & Geometry | Text Styling |
|---|---|---|---|---|
| **Level 1: Active Cursor (Focused)** | `#007AFF` (marked: `#005FCE`) | `#0A84FF` (marked: `#0050B3`) | 1px continuous top/bottom border (`#0062D2` / `#0071E3`) | White text (`#FFFFFF`) |
| **Level 1 + Hover**: Active Focused + Hover | `#1A87FF` (marked: `#0A6DE0`) | `#2491FF` (marked: `#0A60CC`) | Retain active border | White text (`#FFFFFF`) |
| **Level 2: Inactive Cursor** | `#E4E9F0` (marked: `#D0E0F2`) | `#2C3440` (marked: `#1E334D`) | 1px continuous cool grey border (`#D0D8E2` / `#3D4958`) | Normal text / `#003875` (marked) |
| **Level 2 + Hover**: Inactive Cursor + Hover | `#D9DFE8` (marked: `#C4D8EE`) | `#353E4C` (marked: `#253D5C`) | Retain inactive border | Normal text / `#003875` (marked) |
| **Level 3: Marked (Selected, not cursor)** | `#DCEAF8` | `#1A2F47` | 1px continuous selection border (`#99C2EC` / `#2A4B73`) | Blue accent text (`#003875` / `#99CCFF`) |
| **Level 3 + Hover**: Marked + Hover | `#D0E2F4` | `#223B5A` | Retain selection border | Blue accent text (`#003875` / `#99CCFF`) |
| **Level 4: Hover Unselected** | `rgba(0, 0, 0, 0.035)` (`#F5F5F7`) | `rgba(255, 255, 255, 0.045)` (`#262629`) | 1px subtle soft border (`rgba(0, 0, 0, 0.08)` / `rgba(255, 255, 255, 0.10)`) | Normal text (untouched) |

---

## 3. Architecture & Implementation Design

### 3.1 `FileTableView` (`src/atbcmder/ui/file_panel.py`)
- **State Tracking**:
  - `self._hovered_row: int = -1`: Tracks the currently hovered visual row.
  - Enable mouse tracking on both view and viewport:
    ```python
    self.setMouseTracking(True)
    self.viewport().setMouseTracking(True)
    ```
- **Row-Level Event Coordination**:
  - `mouseMoveEvent`:
    - When not rubber-banding, compute `row = self.rowAt(pos.y())`.
    - If `row != self._hovered_row`: update old row and new row viewports via `_update_row_viewport`.
  - `leaveEvent`:
    - If `self._hovered_row != -1`: clear `self._hovered_row = -1` and repaint old hovered row.
  - `_on_scroll_update_hover`:
    - Update `_hovered_row` when the table scrolls under a stationary mouse cursor.
  - `_on_model_reset` & directory switches:
    - Reset `self._hovered_row = -1` to avoid stale row indices.
  - Rubberband dragging:
    - When `_rubberband_active` is True, suppress `_hovered_row` to avoid visual flicker during range selection.
- **Optimized Viewport Invalidation**:
  - Implement `_update_row_viewport(self, row: int) -> None`:
    - Computes `y = self.rowViewportPosition(row)` and `h = self.rowHeight(row)`.
    - Only invalidates `self.viewport().update(0, y, self.viewport().width(), h)`, avoiding full-table repaints.

### 3.2 `MacFileItemDelegate` (`src/atbcmder/ui/delegates.py`)
- **Hover Detection**:
  - Extract view from `option.widget`.
  - `hovered_row = getattr(option.widget, "_hovered_row", -1) if option.widget else -1`
  - `is_hovered = (row == hovered_row) if hovered_row >= 0 else False`
- **Painting Logic**:
  - **Level 1 & 2 & 3 (Highlighted or Marked)**:
    - Apply existing solid fills and borders.
    - If `is_hovered`, apply the brightness-boosted variant.
    - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver` before calling `super().paint()`.
  - **Level 4 (Hovered and Unselected)**:
    - Fill cell rect with neutral micro-translucent background.
    - Draw 1px soft top and bottom borders. Draw left border on column 0, right border on last column.
    - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver` and `opt.state &= ~QStyle.StateFlag.State_Selected`.
    - Set `opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)`.
    - Call `super().paint()`.
  - **Default / Unhovered Unselected**:
    - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver`.
    - Set `opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)`.
    - Call `super().paint()`.

### 3.3 `ThumbnailItemDelegate` & `ThumbnailView` (`src/atbcmder/ui/delegates.py`, `src/atbcmder/ui/thumbnail_view.py`)
- **`ThumbnailView`**:
  - Enable mouse tracking: `self.setMouseTracking(True)` and `self.viewport().setMouseTracking(True)`.
  - Implement `leaveEvent(self, event)`: call `self.viewport().update()` and pass to `super().leaveEvent(event)`.
- **`ThumbnailItemDelegate`**:
  - **Selected Thumbnail**:
    - Detect `is_hovered = bool(opt.state & QStyle.StateFlag.State_MouseOver)`.
    - If hovered, brighten background (`rgba(0, 122, 255, 55)` light, `rgba(10, 132, 255, 85)` dark) and border (`rgba(0, 122, 255, 210)` light, `rgba(10, 132, 255, 230)` dark).
    - Draw blue checkmark badge.
  - **Unselected Thumbnail (Hovered)**:
    - Background: `rgba(0, 0, 0, 0.04)` in light, `rgba(255, 255, 255, 0.05)` in dark.
    - Border: 1px soft grey border `rgba(0, 0, 0, 0.12)` in light, `rgba(255, 255, 255, 0.14)` in dark.
    - Clear `opt.state &= ~QStyle.StateFlag.State_MouseOver` before `super().paint()`.

### 3.4 `ThemeManager` (`src/atbcmder/core/theme_manager.py`)
- Replace `#EEF5FD` in light mode `QTableView::item:hover, QTableWidget::item:hover` with neutral `rgba(0, 0, 0, 0.04)`.
- Update dark mode `QTableView::item:hover` to `rgba(255, 255, 255, 0.05)`.

---

## 4. Edge Cases & Safeguards
1. **Mouse Leaving Table View Area**: `leaveEvent` guarantees `_hovered_row` is reset to `-1` and the previously hovered row is repainted.
2. **Scrolling While Mouse Stationary**: `_on_scroll_update_hover` dynamically recalculates `rowAt(cursor_pos)` to keep hover indicator in sync with the viewport contents.
3. **Model Reset & Filter Operations**: Reset `_hovered_row = -1` in `_on_model_reset` to prevent out-of-bounds row indexing or ghost hover bars.
4. **Rubberband Dragging**: Hover highlights are suppressed while the user is actively drawing a selection rubberband.
5. **No Style Bleed**: `State_MouseOver` is explicitly stripped before delegating to `super().paint()` in `MacFileItemDelegate`, ensuring Qt style sheet defaults cannot accidentally color individual cells blue.

---

## 5. Verification Plan
1. **Unit Tests**:
   - `tests/test_file_panel_hover.py`:
     - Test `FileTableView._hovered_row` updates on `mouseMoveEvent`.
     - Test `FileTableView.leaveEvent` clears `_hovered_row` to `-1`.
     - Test `_update_row_viewport` updates correct bounding region.
     - Test `MacFileItemDelegate.paint` draws neutral hover for unselected row and does not bleed blue.
     - Test `ThumbnailItemDelegate.paint` renders distinct hover and selection borders.
2. **Regression Test Suite**:
   - Run existing `test_file_panel.py`, `test_thumbnail_view.py`, and full test suite to guarantee 0 regressions.
