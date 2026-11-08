# Plan: Issue #177

## Chunk 1 — Core behaviour (TDD)
1. Tests in `tests/test_tabs_settings.py`: near-current insert, option off appends, tabs/QTabWidget
   sync, new tab selected, restore order preserved, search results tab near current.
2. Add `open_new_near_current` default in `core/config.py`, `default_config.xml`, `test_config.xml`.
3. Implement `FilePanel._new_tab_index`.
4. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tabs_settings.py -q`

## Chunk 2 — Options UI + i18n
1. Checkbox in `ui/options/page_tabs.py` (load/save/retranslate) + test.
2. `scripts/update_issue177_i18n.py`, run it.

## Chunk 3 — Verification
1. Full `pytest tests/ -q`.
