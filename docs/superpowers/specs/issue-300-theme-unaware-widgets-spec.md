# Issue #300 — Make theme-unaware widgets follow the palette

Parent Epic: #297 (Step 3 of 7). Depends on #299 (done on this branch).

## Design
- `ui/theme_binding.py`: `bind_theme(widget, apply)` runs `apply` now and on every
  `theme_changed`, holding the widget weakly and disconnecting on `destroyed`;
  `bind_style(widget, template)` keeps a QSS template formatted with the current tokens;
  `theme_tokens()` exposes the tokens (plus `selection_tint`) for templates.
- `ThemeTokens` gains `success` and `warning` (contrast-checked against the surface).
- `theme_styles.accent_button_qss()` builds prominent buttons from the system accent
  (selection colour) with hover/pressed/disabled states.

## Files fixed (13; the 14th listed in the audit, `epub_panel.py`, is the reader's own
Night mode toggle and intentionally uses fixed content colours)
| File | Fix |
|---|---|
| `ui/highlighter.py` | light (IntelliJ) and dark colour sets; switches live and rehighlights |
| `ui/main_window_toolbar.py` | non-flat buttons use `palette(button)` / `palette(mid)` |
| `ui/paywall_dialog.py` | purchase button uses the accent; error text uses `danger` |
| `ui/dialogs.py` | About "Buy Pro" button uses the accent |
| `ui/permission_onboarding.py` | restart button uses the accent; hints use `success` / `secondary` |
| `ui/system_tools/status_popup.py` | accent button; threshold colours use macOS system colours per appearance |
| `ui/universal_viewer/video_osd_overlay.py` | HUD stays dark (over video); slider/progress use the accent, popup menu follows the palette |
| `ui/tutorial/tutorial_overlay.py` | toast uses surface/text/separator |
| `ui/universal_viewer/pdf_thumbnail_list.py` | selection uses the selection colour |
| `ui/universal_viewer/pdf_password_dialog.py` | error text uses `danger` |
| `ui/sync_dirs_subdialogs.py` | skipped note uses `secondary` |
| `ui/options/page_language.py` | detection hint uses `accent` / `warning`, re-coloured live |
| `ui/universal_viewer/markdown_panel.py` | (fixed in #299) dark detection from the app palette |

## Tasks
- [x] Binding helpers and tokens
- [x] Highlighter light/dark sets with live switch
- [x] Accent-coloured controls use the accent/selection colour
- [x] Remaining files above
- [x] Tests: tests/theme/test_theme_aware_widgets.py (incl. regression guard)
- [x] Screenshot check in light and dark (offscreen render of highlighter, overwrite dialog, paywall)
