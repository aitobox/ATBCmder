# Issue 36 Design Specification: Demo Script Directory Synchronization Showcase (cm_SyncDirs)

## 1. Overview & Objective

Enhance `scripts/record_demo.py` to demonstrate ATBCmder's built-in Directory Synchronization feature (`SyncDirsDialog`), showcasing side-by-side folder comparison, difference detection, directional synchronization actions, and comparison filter controls.

## 2. Requirements & Acceptance Criteria

### 2.1 Scope & Functional Requirements
1. **Sync Dialog Automation**:
   - Programmatically construct and display `SyncDirsDialog(left_dir, right_dir, parent=window)` non-modally.
   - Programmatically click the "Compare" button (`btn_compare`) to initiate directory comparison scan between left and right directories.
2. **Feature Highlighting**:
   - Showcase comparison filter options (Show Equal, Show Not Equal, Show Left Only, Show Right Only).
   - Display side-by-side result list view showing file status icons (copy left-to-right, identical, unique).
3. **Non-blocking Closing**:
   - Dwell for screencast capture, then programmatically accept or close the dialog cleanly without blocking the demo runner thread.
4. **HUD Overlay & Bilingual Hints**:
   - HUD indicates "Directory Synchronization" / "文件夹同步对比" with shortcut badge (`cm_SyncDirs`).
   - Clean dwell times and smooth return to demo working directories.

### 2.2 Acceptance Criteria
- [x] Adds demo action opening `SyncDirsDialog` comparing demo left and right directories.
- [x] Automatically executes comparison scan so results populate in the UI.
- [x] Closes dialog cleanly after preset dwell time without blocking the demo runner thread.
- [x] HUD indicates "Directory Synchronization" / "文件夹同步对比" with shortcut badge.
- [x] Supports standalone `--act 8` invocation with `--auto-exit`.

## 3. Architecture & Technical Design

### 3.1 Choreography in `scripts/record_demo.py` (Act 8)

Act 8 will be created as a dedicated Directory Synchronization act:
1. `Act 8.1`: Directory Synchronization Overview (`cm_SyncDirs`).
2. `Act 8.2`: Open `SyncDirsDialog` comparing `left_path` and `right_path` non-modally via helper `open_sync_dialog`.
3. `Act 8.3`: Programmatically trigger directory comparison scan via `dlg.compare_btn.click()`.
4. `Act 8.4`: Highlight filter options: toggle `show_equal_cb` to show identical files.
5. `Act 8.5`: Highlight sync actions: toggle directional filters (`show_copy_right_cb`, `show_copy_left_cb`, `show_conflict_cb`) to show copies and conflicts.
6. `Act 8.6`: Close `SyncDirsDialog` cleanly.
7. `Act 8.7`: Restore demo directories in panels.

### 3.2 Dialog Aliases in `SyncDirsDialog`

In `src/atbcmder/ui/sync_dirs_dlg.py`:
- Add `self.btn_compare = self.compare_btn`
- Add `self.btn_sync = self.sync_btn`
- Add `self.btn_stop = self.stop_btn`
This allows standard property access across all helper functions and scripts.

## 4. Test Strategy

1. `tests/test_demo_sync_dirs.py`:
   - Test Act 8 curriculum generation with `act_filter=8`.
   - Test bilingual banner titles and shortcuts.
   - Test execution of each action in Act 8 with mocked `MainWindow` and real/mock `SyncDirsDialog`.
   - Test non-blocking opening and closing of `SyncDirsDialog`.
2. Full test suite regression run:
   - Run `pytest tests/` via conda environment `ATBCmder` to confirm all tests pass with zero regressions.

## 5. Implementation Task List

- [x] Task 1: Design Directory Synchronization Demo Choreography & Automation Contract
- [x] Task 2: Add `btn_compare` and `btn_sync` aliases in `SyncDirsDialog` for clean programmatic access
- [x] Task 3: Implement `open_sync_dialog` and Act 8 in `scripts/record_demo.py` with comparison scan, filter highlighting, and non-blocking closing
- [x] Task 4: Unit & integration tests for directory sync demo choreography (`tests/test_demo_sync_dirs.py`)
- [x] Task 5: Run full test suite to guarantee zero regressions
- [x] Task 6: Audit with `grill-me` (stress-test and verification)
