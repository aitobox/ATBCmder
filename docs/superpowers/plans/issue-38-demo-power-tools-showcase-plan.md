# Issue 38 Implementation Plan: Demo Script Power Tools Showcase (Quick Filter, Multi-Rename & Transparent Archive VFS)

## Overview
Implement Act 10 in `scripts/record_demo.py` showcasing:
1. Live Quick Filter bar (`cm_QuickFilter`) with typing narrowing and clean dismissal.
2. Batch Multi-Rename Tool dialog (`cm_MultiRename`) with template pattern live preview.
3. Transparent Archive VFS navigation (`vfs://{zip_path}/`) and parent directory return.

---

## Task Breakdown & Ordering

### Step 1: Add Helper Functions in `scripts/record_demo.py` [x]
- [x] `open_multi_rename_dialog(window, filepaths: list[str]) -> QWidget | None`:
  Create `MultiRenameDialog` instance, track in `window._open_viewers`, raise HUD if visible.
- [x] `ensure_demo_zip_archive(target_dir: str) -> str`:
  Check for `ATBCmderScreenshot.zip` in `target_dir` or test cache; create valid zip archive containing sample screenshot and text files if not present.

### Step 2: Implement Act 10 Curriculum in `scripts/record_demo.py` [x]
- [x] Implement `run_act_10()`:
  - 10.1: Overview dwell
  - 10.2: Open Quick Filter overlay (`window.left_panel.show_quick_filter()`)
  - 10.3: Simulate typing text (e.g. "Surface" or "doc") to narrow listing
  - 10.4: Clear and close filter overlay (`window.left_panel._cancel_quick_search()`)
  - 10.5: Multi-select files in active panel
  - 10.6: Launch `MultiRenameDialog` non-modally
  - 10.7: Apply `[C]_[N]` name template and observe table preview
  - 10.8: Safely close `MultiRenameDialog`
  - 10.9: Navigate into `ATBCmderScreenshot.zip` via `vfs://` transparently
  - 10.10: Browse and select inside virtual ZIP directory
  - 10.11: Navigate parent back to local filesystem folder
- [x] Register `(10, run_act_10)` in `acts` list.
- [x] Update CLI argument `--act` choices to `[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]`.

### Step 3: Write Comprehensive Tests in `tests/test_demo_power_tools.py` [x]
- [x] Test Act 10 curriculum structure and action count (11 actions).
- [x] Test bilingual banners (en and zh_CN).
- [x] Test `open_multi_rename_dialog` and `close_dialogs`.
- [x] Test `ensure_demo_zip_archive`.
- [x] Test headless execution with mocked or real window.

### Step 4: Standalone Execution Verification [x]
- [x] Run: `PYTHONPATH=src conda run -n ATBCmder python scripts/record_demo.py --act 10 --no-countdown --speed 10.0 --auto-exit`

### Step 5: Full Regression Testing & Quality Gate [x]
- [x] Run full pytest test suite across the repository to verify 0 regressions.

### Step 6: `grill-me` Stress-Test Audit [x]
- [x] Stress-test against all acceptance criteria and edge cases.
