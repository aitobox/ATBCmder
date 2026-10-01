# Implementation Plan: Issue #18 - Redesign BreadcrumbBar and TabBar

## Context
Refactor BreadcrumbBar and TabBar to eliminate redundant border frames and lines, implementing Apple HIG-compliant borderless tonal surfaces and soft elevated tab cards.

---

### Task 1: Modernize MacBreadcrumbBar in `src/atbcmder/ui/breadcrumb_bar.py`
**Goal**: Remove hard 1px bounding borders from `MacBreadcrumbBar` and polish segment hover states.
- Files: `src/atbcmder/ui/breadcrumb_bar.py`
- Changes:
  - In `MacBreadcrumbBar._update_style()`:
    - Set `border: none;`
    - Set `background: transparent;` or soft subtle tint.
    - Set `border-radius: 6px;`
  - In `SegmentButton._update_style()`:
    - Set hover background to subtle Apple HIG alpha (`rgba(0, 0, 0, 0.05)` light / `rgba(255, 255, 255, 0.08)` dark).
    - Ensure clean text hierarchy (active/last segment semi-bold, earlier segments secondary tint).
  - In `ChevronButton._update_style()`:
    - Set muted separator color (`rgba(60, 60, 67, 0.40)` light / `rgba(235, 235, 245, 0.40)` dark).
- Test Command:
  `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_breadcrumb_bar.py -v`

---

### Task 2: Modernize Theme Stylesheets in `src/atbcmder/core/theme_manager.py`
**Goal**: Eliminate `QTabWidget::pane` box borders and style `QTabBar::tab` as elevated Safari/Finder cards.
- Files: `src/atbcmder/core/theme_manager.py`
- Changes:
  - `MacBreadcrumbBar` style:
    - Replace `border: 1px solid #D8DFE8;` with `border: none; background: transparent;`.
  - `QTabWidget::pane` style:
    - In `_STYLISH_LIGHT_EXTRA`: `border: none; background: #FFFFFF;`
    - In `_STYLISH_DARK_EXTRA`: `border: none; background: #1E1E1E;`
    - In `_CLASSIC_TEMPLATE`: `border: none; background: #FFFFFF;`
    - In `_DARK_EXTRA_TEMPLATE`: `border: none; background: #1E1E1E;`
    - In `_LIGHT_EXTRA_TEMPLATE`: `border: none; background: #FFFFFF;`
  - `QTabBar::tab` style:
    - Inactive tab: `background: transparent; border: none; color: #6E6E73; border-radius: 6px;`
    - Active tab: `background: #FFFFFF; border: none; color: #1D1D1F; font-weight: 600; border-radius: 6px;` (light) / `background: #2C2C2E; border: none; color: #FFFFFF; border-radius: 6px;` (dark)
    - Hover: `background: rgba(0, 0, 0, 0.05);` (light) / `background: rgba(255, 255, 255, 0.08);` (dark)
- Test Command:
  `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_theme_manager.py -v`

---

### Task 3: Polish Tab Indicator in `src/atbcmder/ui/file_panel.py`
**Goal**: Ensure active tab accent indicator uses smooth rounded geometry.
- Files: `src/atbcmder/ui/file_panel.py`
- Changes:
  - Update `ATBTabBar.paintEvent` to render rounded pill accent bar at tab bottom with anti-aliasing.
- Test Command:
  `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel.py -v`

---

### Task 4: Full Verification
**Goal**: Run all test suites across modified components.
- Test Command:
  `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_breadcrumb_bar.py tests/test_macos_tabbar.py tests/test_theme_manager.py -v`
