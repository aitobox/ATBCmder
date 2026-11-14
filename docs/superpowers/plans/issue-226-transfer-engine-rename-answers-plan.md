# Plan: #226 transfer-engine rename answers

1. Add `rename_answer_name` / `rename_answer_target` (done first; pure functions).
2. Tests in `tests/codereview/20261113_230000/test_transfer_rename_answers.py`:
   - helper: path stripping, invalid names, collision → auto-rename
   - io_engine: each answer + AUTO_RENAME_TARGET failure
   - file_ops resolver: `auto_rename` moves target aside, `rename:` lands in target dir
   - stream worker: each answer via `_resolve_existing_target` on a memory fs; `_safe_exists` ls failure; remote overwrite failure keeps original
   - network worker: each answer + each policy at local→local, local→vfs and vfs→local with a mock VFS
   Run → expect failures.
3. Fix io_engine + file_ops → run tests.
4. Fix stream worker → run tests.
5. Fix network worker → run tests.
6. `pytest tests/ -q`, `ruff check src`.
