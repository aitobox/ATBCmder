# Plan: Issue #271

1. Write `tests/theme/test_theme_popup_controls.py` (fails before fix) → verify failure.
2. Edit `src/atbcmder/core/theme_styles.py` with the rules in the spec.
3. Drop `self.queue_tool.setStyleSheet(...)` in `src/atbcmder/ui/copy_dialog.py`.
4. Put `content_input` / `case_sensitive_cb` on separate `QFormLayout` rows in `src/atbcmder/ui/search_dlg.py`.
5. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ -q`; `ruff check src`.
