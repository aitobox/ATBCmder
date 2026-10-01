# Technical Specification: Issue #17 - Redesign FilePanel Drive Bar and Navigation Buttons

## 1. Overview & Problem Statement
In `FilePanel`, `#DriveContainer` sits at the top of each panel. Previously, it had a hard divider line (`border-bottom: 1px solid #D8DFE8;`), creating a cluttered stripe directly above the breadcrumb bar and tabs. Furthermore, the 6 navigation action buttons (`btn_up`, `btn_home`, `btn_root`, `btn_hotlist`, `btn_history`, `btn_equal`) lacked Apple-style borderless squircle styling with smooth hover states.

## 2. Goals & Design Principles (Apple HIG Alignment)
1. **Remove Hard Divider Line**:
   - Eliminate `border-bottom: 1px solid` from `#DriveContainer` across all stylesheets in `theme_manager.py`.
   - Remove redundant container margins/paddings that cause stripe clutter.
2. **Borderless Apple-Style Action Buttons**:
   - Action buttons have `border: none; background: transparent;`.
   - `setAutoRaise(True)` and `setCursor(Qt.CursorShape.PointingHandCursor)` for native macOS responsiveness.
   - Hover state: soft squircle pill `rgba(0, 0, 0, 0.05)` (light) / `rgba(255, 255, 255, 0.08)` (dark) with `border-radius: 5px`.
   - Pressed state: `rgba(0, 0, 0, 0.10)` (light) / `rgba(255, 255, 255, 0.14)` (dark).
3. **Seamless Drive Selector & Storage Meter**:
   - Align margins and spacing so `DriveComboBox` and `MacStorageMeter` integrate naturally without box outlines.

## 3. Architecture & Code Changes
- `src/atbcmder/ui/file_panel.py`:
  - Set `setAutoRaise(True)` and `setCursor(Qt.CursorShape.PointingHandCursor)` on action buttons.
  - Refine layout margins and spacing.
- `src/atbcmder/core/theme_manager.py`:
  - Update `#DriveContainer` across `_STYLISH_LIGHT_EXTRA`, `_STYLISH_DARK_EXTRA`, `_CLASSIC_TEMPLATE`, `_DARK_EXTRA_TEMPLATE`, and `_LIGHT_EXTRA_TEMPLATE`.
  - Add `#DriveContainer QToolButton` styling with squircle hover effects.

## 4. Verification Plan
- Unit tests pass: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel.py tests/test_theme_manager.py -v`.
