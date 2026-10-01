# Implementation Plan: Issue #17 - Redesign FilePanel Drive Bar Controls

## Tasks
1. Update `theme_manager.py`:
   - Remove `border-bottom: 1px solid ...` on `#DriveContainer` across light, dark, classic, and extra templates.
   - Add `#DriveContainer QToolButton` borderless styling with squircle hover effects.
2. Update `src/atbcmder/ui/file_panel.py`:
   - Enable `setAutoRaise(True)` and `PointingHandCursor` for drive action buttons.
   - Tighten spacing and padding for cohesive Apple layout.
3. Verification:
   - Run pytest test suites to ensure zero regressions.
