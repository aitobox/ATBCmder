# Plan: #276 panel and viewer toolbar overflow

1. `overflow_items._button_text`: accessibleName > text with >= 2 letters > first tooltip line > text. Test in `tests/theme/test_overflow_toolbar.py`.
2. `file_panel.py`: create `_drive_overflow` on `drive_container`; `_nav_overflow` on `_navigation_row` (drop `btn_navigation`/`_navigation_menu`); `_apply_header_layout` shows moved buttons and refreshes both controllers; `_update_header_compactness` only sizes combo/meter.
3. `_show_bookmarks_menu` / `_show_history_popup`: anchor via `_header_anchor(button)`.
4. Viewer panels: attach `OverflowController`; image overlay width clamp in `resizeEvent`.
5. Tests: update `tests/panels/test_panel_header_layout.py`, `tests/theme/test_theme_review_regressions.py`; add `tests/viewer/test_viewer_panel_toolbar_overflow.py`.
6. `pytest tests/ -q`, `ruff check src`.
