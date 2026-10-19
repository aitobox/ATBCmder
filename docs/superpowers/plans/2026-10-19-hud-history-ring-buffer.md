# Implementation Plan: HUD System Monitoring Ring Buffer & Allocation Hardening

## Overview
Implement Phase 2 (Option B) memory hardening:
1. Historical monitoring ring buffer capped at 120 samples via `collections.deque(maxlen=120)`.
2. Safe layout cleanup helper `clear_layout` in `qt_utils.py`.
3. In-place reuse of `QTableWidgetItem` and cell widgets in `SystemStatusPanel` and `StatusPopup`.
4. Adaptive stylesheet caching for progress bars.

---

### Task 1: Bounded Ring Buffer in `AtbSysBridge` and `qt_utils.clear_layout`

**Files:**
- Modify: `src/atbcmder/core/atbsys/bridge.py`
- Modify: `src/atbcmder/utils/qt_utils.py`
- Test: `tests/test_system_status_ring_buffer.py`

**Interfaces:**
- `AtbSysBridge.get_history() -> list[StatusSnapshot]`
- `AtbSysBridge.clear_history() -> None`
- `clear_layout(layout: QLayout | None) -> None`

- [x] **Step 1: Write failing tests for AtbSysBridge ring buffer and clear_layout**
- [x] **Step 2: Run test to verify it fails**
- [x] **Step 3: Implement deque(maxlen=120) in bridge.py and clear_layout in qt_utils.py**
- [x] **Step 4: Run test to verify it passes**
- [x] **Step 5: Commit**

---

### Task 2: MetricHistoryGraphWidget & In-Place Reuse in `SystemStatusPanel`

**Files:**
- Modify: `src/atbcmder/ui/system_tools/system_status_panel.py`
- Test: `tests/test_system_status_ring_buffer.py`

**Interfaces:**
- `MetricHistoryGraphWidget(max_points=120)` (with `CpuHistoryGraphWidget` backward-compatible alias)
- `SystemStatusPanel.cpu_chart` & `SystemStatusPanel.mem_chart`
- In-place row/cell update in `_update_processes` and `_update_disks`
- Conditional `_style_progress_bar` update on tier change

- [x] **Step 1: Write failing tests for SystemStatusPanel ring buffer, memory chart, and in-place reuse**
- [x] **Step 2: Run test to verify it fails**
- [x] **Step 3: Implement MetricHistoryGraphWidget, mem_chart, in-place updates and stylesheet caching**
- [x] **Step 4: Run test to verify it passes**
- [x] **Step 5: Commit**

---

### Task 3: In-Place Reuse and CSS Caching in `StatusPopup` and `StatusBarWidget`

**Files:**
- Modify: `src/atbcmder/ui/system_tools/status_popup.py`
- Modify: `src/atbcmder/ui/system_tools/status_bar_widget.py`
- Test: `tests/test_system_status_ring_buffer.py`

**Interfaces:**
- `StatusPopup._update_processes`: in-place item reuse
- `StatusPopup._update_disks`: in-place layout reuse + `clear_layout`
- `_style_bar`: conditional setStyleSheet on tier change

- [x] **Step 1: Write failing tests for StatusPopup and StatusBarWidget in-place reuse and CSS caching**
- [x] **Step 2: Run test to verify it fails**
- [x] **Step 3: Implement in-place reuse and stylesheet tier caching**
- [x] **Step 4: Run test to verify it passes**
- [x] **Step 5: Commit**

---

### Task 4: Full Regression and Churn Verification

**Files:**
- Modify: `tests/test_system_status_ring_buffer.py`
- Verify: Full system status test suite (`tests/test_system_status_panel.py`)

- [x] **Step 1: Write churn simulation test verifying zero object accumulation over 200 consecutive ticks**
- [x] **Step 2: Run all system status tests**
- [x] **Step 3: Commit**
