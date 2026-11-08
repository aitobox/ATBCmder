# Plan: Issue #178

1. Tests first in `tests/test_quick_search_page_settings.py`:
   - page saves/loads `filter_only`
   - panel with option on: `_on_quick_search_triggered("a")` -> overlay mode `filter`,
     model hides non-matching; `select_all` selects only matches; cancel restores all
   - `show_quick_search()` honours the option
   - option off: mode stays `search`, listing not filtered
   Run -> expect failures.
2. Config defaults: `core/config.py`, `resources/default_config.xml`, `resources/test_config.xml`.
3. `ui/options/page_quicksearch.py`: checkbox `_filter_only_check`.
4. `ui/file_panel.py`: `_initial_quick_mode()` used by the two entry points.
5. `scripts/update_issue178_i18n.py` -> pot + all locales, compile .mo.
6. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
