# Plan — Issue #233

1. Tests first (`tests/codereview/20261114_issue233/test_issue233_options_apply.py`):
   direct commands call `cmd_Options` with the right page and `_apply_options_changes` runs on
   accept; packer/hotlist controls are disabled and have tooltips; favorite tabs add/rename/
   delete/reorder are staged until save; cancel leaves the file unchanged; last_loaded remap.
2. `ui/main_window_config_commands.py`, `ui/main_window_navigation.py`: delegate to `cmd_Options`;
   extract `_capture_favorite_tabs()`.
3. `ui/options/page_packer.py`, `ui/options/page_hotlist.py`: disable + tooltip in `retranslate_ui`.
4. `core/favorite_tabs.py`: public `save_sets()`. `ui/options/page_favorite_tabs.py`: staging.
5. `scripts.sync_catalogs`, fill translations, run full suite and ruff.
