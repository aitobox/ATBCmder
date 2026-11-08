# Plan: Issue #181

1. Tests first in `tests/test_show_custom_files.py`:
   - `parse_file_masks` / `matches_file_masks` (separators, case, `*.*`, clearing masks)
   - model: mask hides non-matching files, keeps dirs and `..`, combines with quick filter,
     survives refresh, keeps selection/cursor
   - panel: `set_file_mask` updates indicator; `show_all_files` clears mask + quick filter
   - main window: `cmd_SrcUserDef` with patched `QInputDialog.getText` (ok / cancel),
     `cmd_SrcAllFiles`; registry defaults `Ctrl+F10` / `Ctrl+F11`; actions in Show menu
   Run -> expect failures.
2. `core/quick_search.py`: `parse_file_masks`, `matches_file_masks`.
3. `core/fs_model.py`: `_file_mask`, `file_mask`, `set_file_mask`, shared `_reapply_filters`.
4. `ui/file_panel.py`: `mask_status_label`, `set_file_mask`, `show_all_files`, tab-change refresh.
5. `core/commands/view_commands.py`, `ui/main_window_view_modes.py`, `ui/main_window_menus.py`,
   `ui/options/page_hotkeys.py`, `resources/test_config.xml`.
6. `scripts/update_issue181_i18n.py` -> pot + all locales, compile .mo.
7. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
