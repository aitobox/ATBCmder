# Issue #125 plan

1. Dialog `retranslate_ui` refactors (one file at a time, existing tests after each).
2. Untranslated f-strings → `safe_tr` (sync_dirs_dlg, differ, font_panel).
3. AST rewrite `tr("..") % x` → `safe_tr`; extend `safe_tr` for mappings; convert leftovers.
4. Translations for 18 msgids × 31 locales; recompile .mo.
5. `tests/codereview/20261107_030000/test_i18n_gaps.py`: language-switch tests per dialog,
   broken-catalog fallback, placeholder parity per locale, unsafe-site tracker.
6. Full suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
