# Plan: Issue #198

Files: `src/atbcmder/core/file_ops.py`, `tests/codereview/20261113_issue198/test_delete_trash_classification.py`, `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po` (+ .mo, .pot).

1. Write tests (classification matrix + worker run with mocked trash fn and `resolve_no_trash("skip")`) -> run, expect failures.
2. Implement classifier + `TrashUnavailableError` -> classification tests pass.
3. Implement counters + new message -> worker tests pass.
4. Add msgid "Deleted %d item(s), skipped %d" to .pot and all .po files; compile .mo.
5. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
