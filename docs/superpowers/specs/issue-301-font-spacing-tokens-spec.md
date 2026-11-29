# Issue #301 — Font-size and spacing tokens; honour the font-size setting

Parent Epic: #297 (Step 4 of 7). Depends on #299 (done on this branch).

## Design
- `core/theme_metrics.py`
  - Font roles named after the macOS text styles: caption2 10, caption 11, footnote 12,
    body 13, callout 14, subhead 15, title3 16, title2 18, title1 20 (px at the default
    base size 14).
  - `font_px(role, base=None)` scales by `ui/font_size / 14`, minimum 8px, so the default
    setting renders exactly the sizes the UI had before.
  - Spacing scale on a 4-point grid: xxs 2, xs 4, sm 6, md 8, lg 12, xl 16, xxl 24;
    `spacing(step)`.
  - `ThemeManager.font_px()` / `ThemeManager.spacing()` expose both.
- All 168 QSS `font-size:Npx` literals in 38 `ui/` files now read
  `font-size: {font_px("<role>")}px` (mechanical rewrite; plain strings became f-strings
  with their braces doubled, `bind_style` templates keep working).
- Sizes are resolved when a widget builds its style sheet, so dialogs and panels opened
  after changing `ui/font_size` use the new size; existing margins move to the spacing
  tokens opportunistically (#304).

## Tasks
- [x] theme_metrics module and ThemeManager accessors
- [x] Rewrite all QSS font-size literals in ui/
- [x] Tests: tests/theme/test_theme_metrics.py (scaling, sanitising, no literals left)
