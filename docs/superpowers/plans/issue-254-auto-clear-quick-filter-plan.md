# Plan: Auto-clear quick filter (#254)

1. Add `tests/search/test_quick_filter_auto_clear.py` (TDD, expect failures):
   navigate into subdir / parent / path edit / history back with filter active;
   `cmd_Refresh` clears; `model.refresh()` (watcher path) keeps; mask preserved.
   Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/search/test_quick_filter_auto_clear.py -q`
2. `core/fs_model.py`: `directory_entered` signal, clear in `_on_isdir_result`, rollback reapply.
3. `ui/file_panel.py`: `clear_quick_filter()`, connect in `_connect_tab_signals`.
4. `ui/main_window_file_commands.py`: `cmd_Refresh` clears first.
5. Verify: full pytest suite + `ruff check src`.
