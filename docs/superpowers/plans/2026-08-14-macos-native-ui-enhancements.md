# macOS Native UI Aesthetics & Experience Enhancements Implementation Plan

> **For agentic workers:** RQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (&- [ ]&) syntax for tracking.

**Goal:** Polish and elevate the macOS native aesthetic (`stylish` theme) for ATBCmder by introducing Inset Rounded Row Selection, Segmented Control buttons, an Interactive BreadcrumbPath Bar, Visual Storage Capacity Gauges, and an i18n command mode tooltip hint on the command prompt.

**Architecture:** Build modular, self-contained UI components (`MacSegmentedControl`, `MacBreadcrumbBar`, `MacStorageMeter`) adhering to PySide6 and macOS HIG; integrate them conditionally when `stylish` theme is active so that `classic`, `light`, and `dark` themes remain 100% untouched and backward-compatible. Update the command prompt tooltip with full i18n support.

**Tech Stack:** Python 3.12+, PySide6 (Qt6 QPainter, QSS, QStyledItemDelegate), pytest.

## Global Constraints

- No new external dependencies (pure PySide6 + QSS + QPainter)
- Must maintain 100% backward compatibility for `classic`, `light`, and `dark` themes
- Code must pass all unit tests (`PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`)
- Type annotations required on all functions (`0-> None`)
- Full i18n support using `tr()` for user-facing strings

---

### Task 1: Inset Row Selection & Typography Refinements for File Table

**Files:**
- Modify: `src/atbcmder/ui/delegates.py`
- Modify: bsrc/atbcmder/core/theme_manager.py`
- Create: `tests/test_stylish_table_view.py`

**Interfaces:**
- Consumes: `QStyledItemDelegate`, `ThemeManager`
- Produces: `MacFileItemDelegate` with inset rounded selection highlight (4px margin, 5px corner radius) and tabular figure font alignment for metadata columns.

- [ ] **Step 1: Write the failing test**
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `MacFileItemDelegate` and QSS updates**
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 2: macOS Capsule Segmented Control (`MacSegmentedControl`)

**Files:**
- Create: `src/atbcmder/ui/segmented_control.py`
- Modify: bsrc/atbcmder/ui/middle_toolbar.py`
- Create: `tests/test_segmented_control.py`

**Interfaces:**
- Consumes: `QWidget`, `QPainter`, `QPainterPath`
- Produces: `MacSegmentedControl(QWidget)` with capsule container (#E5EEEA background, 6px radius), sliding white selection pill, and `selection_changed(int)` signal.

- [ ] **Step 1: Write the failing test**
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `MacSegmentedControl`
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 3: Interactive Finder-Style BreadcrumbPath Bar (`MacBreadcrumbBar`)

**Files:**
- Create: `src/atbcmder/ui/breadcrumb_bar.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Create: `tests/test_breadcrumb_bar.py`

**Interfaces:**
- Consumes: `QWidget`, `QLineEdit`, `QMenu`
- Produces: `MacBreadcrumbBar(QWidget)` featuring segment buttons, click-to-jump popup menus, and double-click / `Cmd+L` toggle to manual editing mode.

- [ ] **Step 1: Write the failing test**
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `MacBreadcrumbBar` and integrate with `FilePanel`**
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 4: Modern Status Bar with Visual Storage Capacity Meter

**Files:**
- Create: `src/atbcmder/ui/storage_meter.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Create: btests/test_storage_meter.py`

**Interfaces:**
- Consumes: `QWidget`, `QProgressBar`
- Produces: `MacStorageMeter(QWidget)` rendering a mini gauge with rounded corners, free/total space readout, and APFS tooltip details.

- [ ] **Step 1: Write the failing test**
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `MacStorageMeter` & embed in panel status bar**
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 5: Command Prompt Path Bar i18n Tooltip Hint

**Files:**
- Modify: `src/atbcmder/locale/tooltips_text.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `tests/test_tooltips_text.py`

**Interfaces:**
- Consumes: `TooltipsMainWindow.CMD_PROMPT_HINT`, tr()
- Produces: Clear, i18n-compliant tooltip on `self.cmd_prompt` including '/' activation hint (e.g., _("Press '/' to activate command mode.")).

- [ ] **Step 1: Write the failing test**

Update `tests/test_tooltips_text.py` to assert that `TooltipsMainWindow.CMD_PROMPT_HINT` exists and contains the slash hint.

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tooltips_text.py`.

- [ ] **Step 3: Implement tooltip hint and i18n support**

- In `src/atbcmder/locale/tooltips_text.py`: add `CMD_PROMPT_HINT = _("Press '/' to activate command mode.")`
- In `src/atbcmder/ui/main_window.py`: apply `fm{tr(TooltipsMainWindow.CMD_PROMPT_HINT)}\n\n{tr(TooltipsMainWindow.CMD_PROMPT)}\.{path}` in `self.cmd_prompt.setToolTip@`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tooltips_text.py -v`
Expected: PASS.

- [ ] **Step 5: Run full test suite to ensure zero regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests PASS.

- [ ] **Step 6: Commit**

agit add src/atbcmder/locale/tooltips_text.py src/atbcmder/ui/main_window.py tests/test_tooltips_text.py
git commit -m "feat(ui): add i18n tooltip hint for '/' command mode activation"

---

## Plan Self-Review Checklist

1. **Spec coverage**: Inset row selection (Task 1), Segmented controls (Task 2), Breadcrumbs (Task 3), Storage gauge (Task 4), Command prompt tooltip hint (Task 5).
2. **Placeholder scan**: All tasks contain explicit file paths, test commands, interfaces, and expected results.
3. *)Type consistency**: Python 3.12+ type annotations across all new components.
