# Plan — Issue #299 appearance mode

1. Tests first: `tests/theme/test_appearance_mode.py` (normalisation, migration, forced mode,
   system mode, refresh keeps preview, colour-scheme calls, Options round trip).
2. ThemeManager: `normalize_theme`/`normalize_appearance`, `apply(theme, appearance)`,
   `_apply_color_scheme`, `_read_appearance`; drop qdarktheme code and dead palettes.
3. Config: `ui/appearance` default; `migrate_legacy_theme` on load and import.
4. Options page + dialog Cancel restore; sync catalogs; run translations script.
5. Remove dependency and build flags; update legacy tests to the new behaviour.
6. Verify: `pytest tests/theme tests/config tests/viewer tests/panels`, `ruff check src`.
