# Implementation Plan: Demo Script Directory Synchronization Showcase (cm_SyncDirs)

## Overview
Implement Issue #36: enhance `scripts/record_demo.py` with Act 8 to demonstrate ATBCmder's built-in Directory Synchronization feature (`SyncDirsDialog`), showcasing folder comparison, diff detection, comparison filters, and non-blocking dialog management.

---

## Proposed Changes

### 1. `src/atbcmder/ui/sync_dirs_dlg.py`
- Add convenience button aliases in `SyncDirsDialog.__init__`:
  - `self.btn_compare = self.compare_btn`
  - `self.btn_sync = self.sync_btn`
  - `self.btn_stop = self.stop_btn`

### 2. `scripts/record_demo.py`
- Add helper function `open_sync_dialog(window, left_dir: str, right_dir: str) -> QWidget | None`:
  - Instantiates `SyncDirsDialog` with parent `window`.
  - Calls `dlg.show()` non-modally.
  - Registers dialog in `window._open_viewers` (or closes cleanly via `close_dialogs`).
  - Raises HUD overlay if active.
- Add `run_act_8()` to `build_curriculum`:
  - `Act 8.1`: Directory Synchronization Overview (`cm_SyncDirs`).
  - `Act 8.2`: Open `SyncDirsDialog` comparing `left_path` and `right_path`.
  - `Act 8.3`: Execute Directory Comparison Scan (`dlg.compare_btn.click()`).
  - `Act 8.4`: Filter Showcase: Show Identical / Equal Files (`show_equal_cb.setChecked(True)`).
  - `Act 8.5`: Filter Showcase: Show Differences & Directional Actions.
  - `Act 8.6`: Close `SyncDirsDialog` cleanly via `close_dialogs(window)`.
  - `Act 8.7`: Return to Demo Work Directory.
- Register `(8, run_act_8)` in `acts` list in `build_curriculum`.
- Update command line `--act` parameter `choices=[1, 2, 3, 4, 5, 6, 7, 8]`.

### 3. `tests/test_demo_sync_dirs.py`
- Create unit & integration tests covering:
  - Act 8 curriculum generation with `act_filter=8`.
  - Bilingual HUD banners and shortcuts (`cm_SyncDirs`, `Compare`).
  - Execution of Act 8 action callbacks with dummy window and mock/real `SyncDirsDialog`.
  - Dialog non-blocking opening and closing lifecycle.

---

## Execution Steps

1. **Step 1**: Write test cases in `tests/test_demo_sync_dirs.py` (TDD red phase).
2. **Step 2**: Add button aliases in `src/atbcmder/ui/sync_dirs_dlg.py`.
3. **Step 3**: Implement `open_sync_dialog`, `run_act_8()`, and CLI `--act` choice updates in `scripts/record_demo.py`.
4. **Step 4**: Run pytest on `tests/test_demo_sync_dirs.py` (green phase).
5. **Step 5**: Run full pytest test suite to guarantee zero regressions.
6. **Step 6**: Run `grill-me` audit.
7. **Step 7**: Update state machine to `reviewing` and chain-invoke `atb-github-code-reviewer`.
