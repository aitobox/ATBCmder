# Plan: Issue #200 — Wipe and copy hang on FIFOs

1. Write `tests/codereview/20261113_issue200/test_special_files.py`; each operation runs in a daemon
   thread with a 5 s timeout. Verify all fail (hang) on main.
2. `core/file_ops.py::wipe_path`: gate overwrite on `S_ISREG(lstat)`.
3. `core/file_ops.py::CopyMoveWorker._copy_file_chunked`: stat source, skip non-regular with error.
4. `worker/io_engine.py`: add `errors`; `copy_file` skips non-regular; remove a local `import stat`
   that would shadow the module import. `worker/process_main.py`: report `engine.errors`.
5. Add translations, run `scripts.compile_mo`.
6. Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
