# Implementation Plan: Demo Script Drive Switching and Volume Navigation Demonstration

## Overview
Implement Issue #33: enhance `scripts/record_demo.py` Act 4 to demonstrate drive switching, volume navigation, drive capacity metrics, and drive bar shortcut buttons. In addition, enhance `FilePanel` with automatic `_sync_drive_combo_to_path` to keep the drive selector synchronized with active directory changes.

---

## Proposed Changes

### 1. `src/atbcmder/ui/file_panel.py`
- Add method `_sync_drive_combo_to_path(self, path: str) -> None`:
  - Resolves `path` and compares against available `itemData(i)` in `drive_combo`.
  - Determines the deepest matching prefix mount.
  - Updates `drive_combo.setCurrentIndex(best_idx)` with signals blocked.
- Call `self._sync_drive_combo_to_path(path)` inside `_update_drive_info(self, path: str) -> None`.

### 2. `scripts/record_demo.py`
- Enhance `run_act_4()` inside `build_curriculum`:
  - Implement helper `_select_drive_in_combo(panel, candidate_targets: list[str]) -> bool`:
    - Searches `panel.drive_combo` for candidate paths or keywords.
    - Updates combo index safely.
  - Add actions:
    - `Act 4.1`: Show `nav_drive` tutorial step (`⌥F1`).
    - `Act 4.2`: Open `drive_combo.showPopup()` to showcase mounted volumes and disks.
    - `Act 4.3`: Select Root (`/`) via `drive_combo`, showing file list and root volume capacity.
    - `Act 4.4`: Select secondary volume or Home via `drive_combo`, highlighting capacity meter.
    - `Act 4.5`: Click `btn_home` (`~`) to jump to user Home.
    - `Act 4.6`: Click `btn_root` (`⌃\`) to jump to system Root.
    - `Act 4.7`: Click `btn_up` (`⌘↑`) to navigate to parent.
    - `Act 4.8`: Restore demo work volume / directory (`left_path`).
    - `Act 4.9` - `Act 4.14`: Retain subdirectory navigation and history back sequence.

### 3. `tests/test_demo_drive_navigation.py`
- Test cases covering:
  - Act 4 queue generation with `act_filter=4`.
  - Verification of bilingual HUD banners and shortcuts (`⌥F1`, `~`, `⌃\`, `⌘↑`, `⌘[`).
  - Execution of Act 4 action callbacks on a test window without exceptions.
  - `FilePanel._sync_drive_combo_to_path` behavior on root, home, and subdirectories.

---

## Execution Steps

1. **Step 1**: Write test cases in `tests/test_demo_drive_navigation.py` (TDD - red phase).
2. **Step 2**: Implement `_sync_drive_combo_to_path` in `src/atbcmder/ui/file_panel.py`.
3. **Step 3**: Implement enhanced Act 4 choreography in `scripts/record_demo.py`.
4. **Step 4**: Run pytest on `tests/test_demo_drive_navigation.py` (green phase).
5. **Step 5**: Run full pytest suite to verify zero regressions.
6. **Step 6**: Run `grill-me` audit.
7. **Step 7**: Update state machine and hand off to code review.
