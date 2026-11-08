# Plan: Issue #180 — Tab locking

TDD per task; tests in `tests/test_tab_locking.py`.

1. `core/fs_model.py`: add `navigation_guard` attr, `bypass_guard` kwarg on `navigate_to`; guard check after
   short-circuit; restore `_history_snapshot` on rejection. Test: guard False → path unchanged, history index kept.
2. `ui/file_panel_tab.py`: `lock_mode` property/setter, `base_path`, `locked_navigation_requested` signal,
   `_navigation_guard`, `reset_to_base()`; `collect_tab_state`/`restore_tab_state` carry lock data.
3. `ui/file_panel.py`: connect signal in `add_tab`; `add_tab(index=...)`; `_on_locked_navigation`;
   `set_tab_lock_mode`; `revert_tab_to_base`; call from `_on_tab_changed`, root button; bypass in error fallbacks.
   `ui/file_panel_tabbar.py`: re-click revert. `ui/main_window_panel_commands.py`: root + lock commands.
4. Context menu actions (QActionGroup, exclusive) + zh_CN etc. translations for new strings.
5. `core/session_manager.py`: TabState fields; XML save/load.
6. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
