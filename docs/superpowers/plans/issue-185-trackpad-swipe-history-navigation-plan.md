# Plan: Issue #185

1. Tests first in `tests/test_trackpad_navigation.py` (synthetic `QWheelEvent`s with phases). Run → fail.
2. `core/config.py`: add `trackpad_swipe_navigation: False` under `view`.
3. New `ui/trackpad_navigation.py` with `TrackpadNavigationFilter`.
4. `ui/file_table_view.py`: install filter on viewport; `_on_trackpad_navigate` → `execute_command`.
5. `ui/options/page_fileview.py`: "Navigation" group with checkbox.
6. `scripts/update_issue185_i18n.py` → pot + all locales, compile .mo.
7. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
