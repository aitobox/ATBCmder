# Plan: Issue #122 (see spec `docs/superpowers/specs/issue-122-atomic-saves-encoding-spec.md`)

Tests: `tests/codereview/20261106_atomic/test_atomic_writes_encoding.py`

1. Write failing tests for: helper (replace, mode kept, symlink kept, encode error leaves file, temp cleaned on failure),
   encoding detection on `'中文测试内容'*1000`, diff viewer save with unencodable text, file associations save,
   image editor overwrite confirm/error/close-unsubscribe, log pruning leaves unrelated `notes_2026-01-01.log`.
2. Implement helper; switch callers one by one; re-run tests until green.
3. Add translations for new strings (check how existing locale files are maintained).
4. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q` — only baseline failures allowed.
