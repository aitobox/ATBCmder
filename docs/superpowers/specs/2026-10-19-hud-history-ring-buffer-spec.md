# Specification: HUD System Monitoring Ring Buffer & Allocation Hardening (Phase 2 / Option B)

## 1. Background & Objectives
In Phase 1, we eliminated the ~1.1 GB `IOSurface` window retention leak.
In Phase 2 (Option B), we address heap fragmentation, churn, and high-frequency UI allocations in the system monitoring subsystem (`atbsys` HUD / `SystemStatusPanel` / `StatusPopup` / `StatusBarWidget`):
1. **Capped Historical Samples (`collections.deque(maxlen=120)`)**:
   - Long-term background monitoring must never allocate unbounded snapshot lists.
   - Both `AtbSysBridge` and `SystemStatusPanel` will maintain bounded ring buffers of up to 120 sampling points (representing 2 minutes at 1 Hz).
   - Graph widgets (`MetricHistoryGraphWidget`, `CpuHistoryGraphWidget`) will operate on `deque(maxlen=120)`.
2. **In-Place Widget & Table Item Reuse**:
   - `_update_processes` in `SystemStatusPanel` and `StatusPopup` currently instantiates 20-50 `QTableWidgetItem` objects every second. They will be updated in-place (`item.setText(...)`, `item.setData(...)`).
   - `_update_disks` in `SystemStatusPanel` currently instantiates new `QWidget`, `QHBoxLayout`, `QProgressBar`, and `QLabel` every second. They will be instantiated once and reused in-place.
3. **Safe Layout Cleanup (`clear_layout`)**:
   - Implement recursive layout clearing in `src/atbcmder/utils/qt_utils.py` that properly deletes all widgets, child layouts, and `QSpacerItem` objects, preventing the `QWidgetItemV2` and `QSpacerItem` leaks identified by `leaks`.
4. **CSS Engine Optimization**:
   - Avoid re-invoking `setStyleSheet(...)` every 1.0 second on mini progress bars when the usage color tier has not changed.

## 2. Technical Design

### 2.1 `src/atbcmder/core/atbsys/bridge.py`
- Add `self._history: deque[StatusSnapshot] = deque(maxlen=120)` in `AtbSysBridge.__init__`.
- In `_handle_status_line`: append valid `snapshot` to `self._history`.
- Provide `get_history() -> list[StatusSnapshot]` and `clear_history() -> None`.

### 2.2 `src/atbcmder/utils/qt_utils.py`
- Add `clear_layout(layout: QLayout | None) -> None`:
  Recursively removes and deletes all widgets (`deleteLater()`), sub-layouts (`deleteLater()`), and spacers.

### 2.3 `src/atbcmder/ui/system_tools/system_status_panel.py`
- Refactor `CpuHistoryGraphWidget` into generic `MetricHistoryGraphWidget` (with `CpuHistoryGraphWidget` alias):
  - `max_points: int = 120` default.
  - `self._history: deque[float] = deque(maxlen=max_points)`.
- In `_create_cpu_card`: `self.cpu_chart = MetricHistoryGraphWidget(max_points=120, parent=box)`.
- In `_create_mem_card`: add `self.mem_chart = MetricHistoryGraphWidget(max_points=120, parent=box)` to visualize memory pressure history.
- Pre-seed history on panel initialization from `self._bridge.get_history()`.
- In `_update_processes`: reuse table items in-place.
- In `_update_disks`: reuse cell widgets in-place.
- In `_style_progress_bar`: only update stylesheet if color tier changes.

### 2.4 `src/atbcmder/ui/system_tools/status_popup.py`
- In `_update_processes`: reuse table items in-place.
- In `_update_disks`: reuse row layouts in-place; use `clear_layout` on count changes.
- In `_style_bar`: only update stylesheet on tier change.

### 2.5 `src/atbcmder/ui/system_tools/status_bar_widget.py`
- In `_style_bar`: only update stylesheet on tier change.

## 3. Testing & Verification
- Unit test in `tests/test_system_status_ring_buffer.py`:
  - Test ring buffer capped at 120 entries with FIFO eviction.
  - Test pre-seeding history into `SystemStatusPanel`.
  - Test in-place item reuse in `proc_table` and `disk_table` (identity of item unchanged across updates).
  - Test `clear_layout` cleans all widgets and spacers.
  - Test `_style_bar` does not re-apply stylesheet when value stays in same threshold tier.
- Full regression check across `tests/test_system_status_panel.py` and full suite.
