# 统一文件面板驱动器/路径选择框与Tab标签栏的UI风格、间距及高度底部对齐 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 统一双文件面板（FilePanel）顶部驱动器/路径下拉框与Tab标签栏的UI设计风格，保证两者横向高度严格一致（28px）、垂直底部对齐，并在驱动器框与标签栏之间提供 >= 6px（8px）的视觉呼吸间隔。

**Architecture:** 
1. 在 `file_panel.py` 中引入 `DriveCornerContainer`，使用包含右外边距（8px）和底部对齐约束的布局承载 `DriveComboBox`，并在主题切换与单Tab模式下安全迁移。
2. 在 `theme_styles.py` 中将 `QTabBar::tab` 与 `QComboBox#DriveComboBox` 的高度、圆角（6px）、边框及内边距严格规范为 28px macOS 原生风格。
3. 在 `theme_manager.py` 中的 Classic、Dark、Light 模板中同步补齐该规范，确保全主题一致性。
4. 补充自动化测试用例，覆盖边距、高度、底部对齐及跨主题切换生命周期。

**Tech Stack:** Python 3.12, PySide6 (Qt6), pytest-qt

**Spec:** [issue-78-tab-drive-combo-alignment-spec.md](file:///Users/brainzhang/orca/workspaces/ATBCmder/enhancement-ui-tab-ui/docs/superpowers/specs/issue-78-tab-drive-combo-alignment-spec.md)

## Global Constraints
- Python 3.12+ with complete type hints on all functions and methods.
- UI elements must maintain i18n support (`tr()`, `safe_tr()`) and accessibility properties (`accessibleName`, `toolTip`).
- High-confidence autonomous execution (confidence >= 90%).
- All unit tests must pass with zero regressions (`conda run -n ATBCmder pytest`).

## Review Focus
- Tab bar with single tab or hidden tab bar doesn't cause orphaned or crashed widgets when switching back.
- Theme switching from stylish to dark/light/classic and back preserves corner widget placement and spacing.
- Focused state of `DriveComboBox` does not jitter or change overall 28px height.
- Drive popup continues auto-expanding to display long paths without clipping.
- Distance between right border of `DriveComboBox` and left border of the first tab remains >= 6px.

---

### Task 1: 在 `src/atbcmder/ui/file_panel.py` 中实现 `DriveCornerContainer` 并完善挂载生命周期

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:1516-1865`
- Test: `tests/test_file_panel.py`

**Interfaces:**
- Produces: `class DriveCornerContainer(QWidget)`
- FilePanel property: `self.drive_corner_container: DriveCornerContainer`

- [ ] **Step 1: Write failing unit test for `DriveCornerContainer` instantiation and corner attachment**
- [ ] **Step 2: Run test to verify failure**
- [ ] **Step 3: Implement `DriveCornerContainer` class in `src/atbcmder/ui/file_panel.py`**
- [ ] **Step 4: Update `FilePanel.__init__`, `_attach_navigation_row`, and `_apply_header_layout` to use `drive_corner_container`**
- [ ] **Step 5: Run test to verify pass**
- [ ] **Step 6: Commit changes**

---

### Task 2: 在 `src/atbcmder/core/theme_styles.py` 中统一样式规范 (28px 高度、6px 圆角、8px 边距)

**Files:**
- Modify: `src/atbcmder/core/theme_styles.py:56-86`
- Test: `tests/test_file_panel.py`

**Interfaces:**
- Updates `build_stylish_qss(tokens, font_size)` to output unified rules for `QTabBar::tab` and `QComboBox#DriveComboBox`.

- [ ] **Step 1: Write failing test verifying QSS height definitions for QTabBar::tab and QComboBox#DriveComboBox**
- [ ] **Step 2: Run test to verify failure**
- [ ] **Step 3: Modify `build_stylish_qss` in `src/atbcmder/core/theme_styles.py`**
- [ ] **Step 4: Run test to verify pass**
- [ ] **Step 5: Commit changes**

---

### Task 3: 在 `src/atbcmder/core/theme_manager.py` 的 Classic/Dark/Light 模板中同步更新样式

**Files:**
- Modify: `src/atbcmder/core/theme_manager.py:87-320`
- Test: `tests/test_file_panel.py`

**Interfaces:**
- Updates `_CLASSIC_TEMPLATE`, `_DARK_EXTRA_TEMPLATE`, `_LIGHT_EXTRA_TEMPLATE`.

- [ ] **Step 1: Write failing test verifying theme templates contain 28px height and 6px border-radius for tab and DriveComboBox**
- [ ] **Step 2: Run test to verify failure**
- [ ] **Step 3: Modify theme templates in `src/atbcmder/core/theme_manager.py`**
- [ ] **Step 4: Run test to verify pass**
- [ ] **Step 5: Commit changes**

---

### Task 4: 编写并扩展 `tests/test_file_panel.py` 自动化测试

**Files:**
- Modify: `tests/test_file_panel.py`

**Interfaces:**
- New test: `test_drive_combo_and_tab_bar_alignment_and_spacing`
- New test: `test_drive_combo_theme_switch_lifecycle`
- Fix existing: `test_drive_combo_box_many_items_and_file_panel_integration`

- [ ] **Step 1: Implement alignment, spacing (>= 6px), height (28px) and theme switching tests**
- [ ] **Step 2: Fix `test_drive_combo_box_many_items_and_file_panel_integration` assertion to check drive combo responsiveness**
- [ ] **Step 3: Run `pytest tests/test_file_panel.py -v`**
- [ ] **Step 4: Verify all tests in `test_file_panel.py` pass**
- [ ] **Step 5: Commit changes**

---

### Task 5: 全量测试验证、grill-me 压力审计与状态推进

**Files:**
- All affected files and `.github-agent-state.yml`

- [ ] **Step 1: Run full test suite `conda run -n ATBCmder pytest tests/` to confirm 0 regressions**
- [ ] **Step 2: Conduct `grill-me` stress-test audit on deliverables**
- [ ] **Step 3: Update GitHub issue with completed task checkboxes**
- [ ] **Step 4: Transition agent state to `reviewing` and trigger `atb-github-code-reviewer`**
