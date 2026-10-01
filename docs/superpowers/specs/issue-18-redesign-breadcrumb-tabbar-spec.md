# Technical Specification: Issue #18 - Redesign BreadcrumbBar and TabBar with Apple HIG Borderless Tonal Surfaces

## 1. Overview & Problem Statement
Currently, the upper navigation region of `FilePanel` suffers from excessive visual boundaries ("line soup" / "box-in-box" anti-pattern). Specifically:
- `MacBreadcrumbBar` is enclosed in an isolated box with a 1px solid border (`#D8DFE8` or `#D0D0D4`) and heavy vertical bounds.
- `QTabWidget::pane` applies a 1px border around the entire tab content area (`border: 1px solid #D8DFE8`).
- `QTabBar::tab` renders 1px rectangular outlines around all inactive and active tabs.
- Combined with `#DriveContainer` and column headers, 5 horizontal divider lines/boxes are stacked within ~120px, creating visual clutter and fragmentation.

## 2. Goals & Design Principles (Apple HIG Alignment)
1. **Tonal Contrast Over Hard Lines**: Replace 1px static border rectangles with soft surface depth.
   - Header area (`MacBreadcrumbBar` and `QTabBar` area) sits on a subtle muted background tint (`#F5F6F8` ~ `#F2F4F7` in light, `#232326` ~ `#28282B` in dark).
   - Content area (`FileTableView`) sits on pure surface background (`#FFFFFF` in light, `#1E1E1E` in dark).
2. **Borderless Breadcrumb Navigation**:
   - Remove `border: 1px solid` from `MacBreadcrumbBar`.
   - Make `MacBreadcrumbBar` background seamlessly blend or use an integrated subtle capsule (`rgba(0, 0, 0, 0.03)` / `rgba(255, 255, 255, 0.04)`).
   - Segments (`SegmentButton`) feature soft squircle hover feedback (`border-radius: 4px`, `rgba(0, 0, 0, 0.05)`).
   - Chevrons and separators are softened (`rgba(60, 60, 67, 0.45)` / `rgba(235, 235, 245, 0.45)`).
3. **Safari / Finder-Style Elevated Tab Cards**:
   - Remove the `QTabWidget::pane` box border (`border: none`).
   - Active Tab: Elevated card (`#FFFFFF` in light mode, `#2C2C2E` in dark mode) with `border-radius: 6px` and clean typography (`font-weight: 600`), distinguished from header background via subtle contrast.
   - Inactive Tabs: Borderless, blending into background, gently highlighting on hover (`rgba(0, 0, 0, 0.05)`).
   - Active Tab indicator: Crisp, rounded accent pill bar at tab bottom in active panel (`#007AFF` / `#0A84FF`).

## 3. Architecture & Code Changes

### 3.1 `src/atbcmder/ui/breadcrumb_bar.py`
- In `MacBreadcrumbBar._update_style()`:
  - Remove `border: 1px solid {border_color};`
  - Set `background: transparent;` or soft capsule tint `rgba(0, 0, 0, 0.03)`.
  - Set `border: none;` and comfortable padding.
- In `SegmentButton._update_style()`:
  - Ensure hover states use Apple-standard hover tint (`rgba(0, 0, 0, 0.05)` in light, `rgba(255, 255, 255, 0.08)` in dark).
- In `ChevronButton._update_style()` and `BreadcrumbEllipsisButton._update_style()`:
  - Soften separator contrast and ensure borderless presentation.

### 3.2 `src/atbcmder/core/theme_manager.py`
- `MacBreadcrumbBar` CSS selector:
  - Replace `border: 1px solid #D8DFE8;` with `border: none; background: transparent;`.
- `QTabWidget::pane` CSS selector:
  - Replace `border: 1px solid #D8DFE8;` (and `#38383A`, `#D0D0D4`, `#3A3A3C`) with `border: none; top: 0px;`.
- `QTabBar::tab` CSS selector:
  - Light mode: Inactive tabs `background: transparent; border: none; color: #6E6E73; border-radius: 6px;`.
  - Light mode: Active tab `background: #FFFFFF; color: #1D1D1F; font-weight: 600; border: none; border-radius: 6px;`.
  - Dark mode: Inactive tabs `background: transparent; border: none; color: #8E8E93; border-radius: 6px;`.
  - Dark mode: Active tab `background: #2C2C2E; color: #FFFFFF; font-weight: 600; border: none; border-radius: 6px;`.
- Update across all theme templates: Default/Stylish, Dark, Classic, Dark Extra, Light Extra.

### 3.3 `src/atbcmder/ui/file_panel.py`
- `ATBTabBar.paintEvent`:
  - Draw bottom accent bar with rounded pill geometry for active tab in active panel.
- Ensure `layout.setSpacing` and margins avoid unnecessary gaps.

## 4. Verification Plan
- Unit and UI test suite passes:
  `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_breadcrumb_bar.py tests/test_macos_tabbar.py tests/test_theme_manager.py tests/test_file_panel.py -v`
- Visual checks in both Light and Dark mode.
