# Issue #302 — Enlarge middle toolbar icons to at least 20px

Parent Epic: #297 (Step 5 of 7).

## Root cause
The global stylish QSS gives every `QToolButton` 3px padding plus a 1px border. The
middle toolbar buttons were sized `icon_size + 4` (28px for the default 24px icon), which
left a 20px content rect, so Qt scaled the 24px icon down; with the Retina font metrics
and the Lucide padding the visible glyph ended up around 12–14px.

## Fix
- Middle toolbar buttons set their own `padding: 1px` in every style (stylish, flat, non-flat).
- Button size = `max(24, bar_size, icon_size + 2 * (border + padding))`, so the icon is
  never scaled down and the hit target is at least 24px (`MIN_HIT_TARGET`).
- Same code path for vertical and horizontal panel layouts. The main toolbar is untouched.

## Tasks
- [x] Find the cause (padding vs. button size)
- [x] Fix sizing and padding
- [x] Tests: tests/panels/test_middle_toolbar_icon_size.py (both orientations, both themes, larger icon size; fails before the fix)
