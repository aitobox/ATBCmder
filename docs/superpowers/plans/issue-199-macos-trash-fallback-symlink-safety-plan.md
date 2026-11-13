# Plan — Issue #199

1. Add `tests/codereview/20261113_issue199/test_macos_trash_fallback.py`
   (send2trash import forced to fail; `subprocess.run` mocked; never touches the
   real Trash). Run → expect failures.
2. Edit `src/atbcmder/platform/macos.py::send_to_trash` per spec. Run new tests → pass.
3. Update `tests/test_macos.py::test_fallback_when_send2trash_missing` to patch
   platform `darwin`, a failing `osascript`, and same `st_dev`.
4. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
5. Commit `fix(trash): ... (fixes #199)`.
