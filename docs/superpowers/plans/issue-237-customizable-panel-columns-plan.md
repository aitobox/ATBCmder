# Plan: Issue #237 — customizable panel columns

Spec: `docs/superpowers/specs/issue-237-customizable-panel-columns-spec.md`

1. `src/atbcmder/core/panel_columns.py` + `tests/test_panel_columns.py` (TDD: normalization).
2. `core/config.py` defaults + migration; `resources/default_config.xml`, `resources/test_config.xml`,
   `docs/wiki/design/config_management.md`; update `tests/test_config.py`.
3. `ui/file_table_view.py`: `apply_column_config`, `set_brief_view`, `_on_section_moved`,
   visual-order last column in `_on_section_resized`; tests in `tests/test_panel_columns.py`.
4. `ui/options/page_fileview.py` Columns group; tests in `tests/test_panel_columns.py`.
5. `ui/main_window_file_commands.py` hot reload.
6. `python -m scripts.sync_catalogs`; translate new msgids in all catalogs.
7. `QT_QPA_PLATFORM=offscreen pytest tests/ -q`; `ruff check src`.
