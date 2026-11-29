# Issue #299 — Appearance mode System/Light/Dark; retire qdarktheme themes

Parent Epic: #297 (Step 2 of 7). Blocks #300, #301.

## Problem
The `dark` and `light` themes used `pyqtdarktheme-fork`, ignored the system appearance and
changed the layout. `create_dark_palette`/`create_light_palette` were dead code.

## Design
- New setting `ui/appearance` = `system` (default) | `light` | `dark`, used by `stylish`.
- `ThemeManager.apply(theme, appearance=None)`; *appearance* defaults to the saved setting.
  `get_appearance_mode()` exposes it. `refresh()` and system changes re-apply with the
  current mode, so an unsaved Options preview is not reverted.
- Forcing Light/Dark calls `QStyleHints.setColorScheme()` (Qt 6.8+), which also switches
  native window chrome on macOS; `system` calls `unsetColorScheme()`. If the platform
  cannot switch (offscreen), the appearance state is overridden and the native colours of
  the other appearance are dropped so the built-in tokens are used. The accent is kept.
- `classic` is kept and always follows the system (no override).
- Migration (`migrate_legacy_theme`, every load and import): `dark` → `stylish` + Dark,
  `light` → `stylish` + Light. `normalize_theme()` maps the legacy names at runtime too.
- Removed: qdarktheme branch, `DARK_EXTRA_QSS`/`LIGHT_EXTRA_QSS` templates, dead palette
  functions, orphaned chevron constants, the `pyqtdarktheme-fork` dependency and its
  Nuitka `--include-package-data` flags, the test-suite qdarktheme mock.
- Options → General: Theme combo (Classic, macOS Native) plus an Appearance combo
  (System, Light, Dark), enabled only for macOS Native, live preview, Cancel restores both.
- Custom QSS still applies on top (theme sheet is unchanged in shape).

## Tasks
- [x] Appearance mode in ThemeManager with colour-scheme override and fallback
- [x] Remove qdarktheme themes, dependency, build flags and dead palette code
- [x] Config default and legacy migration on load/import
- [x] Options UI with buddies, tooltip, retranslate_ui, Cancel restore
- [x] i18n: 3 new msgids translated in all 31 catalogs
- [x] Tests: tests/theme/test_appearance_mode.py; legacy tests updated
