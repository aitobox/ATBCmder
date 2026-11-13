# Issue #201 — Plan

Tests: `tests/codereview/20261113_150000/test_issue201_small_fixes.py`.

1. Write failing tests for source_ast, parse_slice (`txt.txt` + `[E1-2]`, empty name/ext), uninstall
   partial success (send_to_trash patched, bridge returns False / completes with failure).
2. Fix `source_ast.py` (`path` -> `filepath`).
3. Refactor `parse_slice(template, prefix, text)`; apply N then E on both templates.
4. Uninstall: `_app_trashed` flag, `_on_app_trashed_remnants_failed()`, `_record_audit()` helper.
5. Add translations (`scripts/update_issue201_i18n.py`), recompile `.mo`.
6. Remove duplicates; verify `ruff check --select F811,F601 src` clean.
7. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
