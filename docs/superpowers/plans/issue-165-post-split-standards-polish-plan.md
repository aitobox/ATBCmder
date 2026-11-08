# Issue #165 — Implementation plan

1. Write `tests/test_issue_165_post_split_polish.py` (dialog detail/retranslate, FilePanel close cleanup, unknown-command warning).
2. Implement the dialog, closeEvent move and warning; run the new tests.
3. Apply annotations / import ordering; AST-parse every touched file.
4. Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
