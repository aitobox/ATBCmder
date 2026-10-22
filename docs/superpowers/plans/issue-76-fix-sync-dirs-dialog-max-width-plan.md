# Implementation Plan: Issue #76 - 限制目录同步窗口最大宽度并防止比对时无限制横向撑宽

## Task 1: Write TDD Tests for Max Width & Status Label Sizing
- Create `tests/test_sync_dirs_max_width.py`.
- Tests to include:
  1. `test_sync_dirs_dialog_maximum_width_constraint`: Verify `maximumWidth()` is clamped between 1020 and 1600 (or `screen_w * 0.9`).
  2. `test_sync_dirs_status_label_wrap_and_size_policy`: Verify `status_lbl.wordWrap()` is `True`, horizontal size policy is `QSizePolicy.Policy.Ignored`.
  3. `test_sync_dirs_long_status_text_does_not_expand_dialog`: Verify that setting a 500-char path on `status_lbl` does not inflate `minimumSizeHint().width()` beyond `maximumWidth()`.
  4. `test_sync_dirs_load_settings_clamps_excessive_width`: Mock `Config` with `window_width = 4000`, call `_load_settings()`, verify loaded width is `<= maximumWidth()`.
  5. `test_sync_dirs_save_settings_clamps_excessive_width`: Mock dialog width to 3000, call `_save_settings()`, verify config has `window_width <= maximumWidth()`.
- Run tests: Confirm failure on unpatched codebase.

## Task 2: Implement Width Constraints & Status Label Policy in `src/atbcmder/ui/sync_dirs_dlg.py`
- Import `QGuiApplication` and `QSizePolicy`.
- In `SyncDirsDialog.__init__`:
  - Calculate `max_w = min(1600, max(1020, int(screen_w * 0.9)))` using `self.screen() or QGuiApplication.primaryScreen()`.
  - Apply `self.setMaximumWidth(max_w)`.
  - Configure `self.status_lbl.setWordWrap(True)` and `self.status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)`.
- In `SyncDirsDialog._load_settings`:
  - Clamp `win_w = min(win_w, self.maximumWidth())`.
- In `SyncDirsDialog._save_settings`:
  - Clamp `cfg.set("sync_dirs", "window_width", min(self.width(), self.maximumWidth()))`.
- Re-run `tests/test_sync_dirs_max_width.py`: Confirm all pass.

## Task 3: Regression Testing & State Transition
- Run `tests/test_sync_dirs.py` (62 tests) and `tests/test_sync_dirs_max_width.py`.
- Verify clean status and transition state to `reviewing`.
- Hand off to `atb-github-code-reviewer`.
