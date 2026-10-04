# Issue 33 Design Specification: Demo Script Drive Switching and Volume Navigation Demonstration

## 1. Overview & Objective

Enhance `scripts/record_demo.py` with an automated demo choreography that showcases switching disk drives and volumes, demonstrating ATBCmder's drive selector dropdown (`DriveComboBox`), dynamic storage capacity indicators (`drive_info_label` and `storage_meter`), and quick navigation buttons (`btn_root`, `btn_home`, `btn_up`).

## 2. Requirements & Acceptance Criteria

### 2.1 Scope & Functional Requirements
1. **Drive Selector Interaction**:
   - Programmatically interact with `FilePanel.drive_combo` (`DriveComboBox`) to display mounted volumes and disks.
   - Programmatically trigger drive switching across available mount points (e.g., Home `~`, Root `/`, and mounted volume `/Volumes/NASPool` or system volume).
   - Verify file panel table updates smoothly upon drive selection.
2. **Drive Capacity & Storage Meter Metrics**:
   - Highlight the dynamic drive storage capacity label (`drive_info_label`) and progress meter (`storage_meter`).
   - Ensure capacity calculations reflect decimal gigabytes (macOS standard).
3. **Drive Bar Shortcut Buttons**:
   - Showcase quick navigation buttons in the drive bar:
     - `btn_home` (`~`)
     - `btn_root` (`⌃\`)
     - `btn_up` (`⌘↑`)
4. **Drive Combo Auto-Synchronization**:
   - Enhance `FilePanel` with `_sync_drive_combo_to_path(path)` to automatically select the matching mount point in `drive_combo` when navigation occurs through any mechanism.
5. **HUD Overlay & Timing**:
   - Provide clear HUD banner titles and shortcuts (e.g. `⌥F1` / `Drive & Volume Selector`).
   - Support bilingual English and Simplified Chinese titles and labels.
   - Ensure clean dwell times and seamless navigation back to the demo source directory.

### 2.2 Acceptance Criteria
- [ ] Added new demo actions in `scripts/record_demo.py` demonstrating drive switching.
- [ ] Successfully triggers `drive_combo` index change and updates the file panel table.
- [ ] Shows drive capacity / free space updates in the drive bar.
- [ ] Returns to default demo paths after the drive showcase concludes.
- [ ] HUD displays bilingual (EN/ZH) banner titles and shortcut hints.
- [ ] Zero UI freezing or unhandled exceptions during drive switching.

## 3. Architecture & Technical Design

### 3.1 Choreography in `scripts/record_demo.py` (Act 4)

Act 4 will be updated to orchestrate:
1. `Act 4.1`: Onboarding tutorial step for `nav_drive` ("Drive & Volume Selector", `⌥F1`).
2. `Act 4.2`: Open `drive_combo` popup to showcase available disks and volumes (`⌥F1`).
3. `Act 4.3`: Programmatic drive switch via `drive_combo` to Root (`/`), displaying root filesystem files and updated capacity meter.
4. `Act 4.4`: Programmatic drive switch via `drive_combo` to mounted volume or secondary mount, showcasing dynamic storage capacity (`free_gb / total_gb Free`).
5. `Act 4.5`: Click `btn_home` (`~`) in the drive bar to jump to user Home.
6. `Act 4.6`: Click `btn_root` (`⌃\`) in the drive bar to jump to system Root.
7. `Act 4.7`: Click `btn_up` (`⌘↑`) in the drive bar to navigate to parent.
8. `Act 4.8`: Restore demo work volume and directory (`left_path`).
9. `Act 4.9` to `4.14`: Retain existing directory navigation, parent traversal, and history navigation sequence (`nav_parent`, `cm_ChangeDirToParent`, `nav_history_prev`, `cm_ViewHistoryPrev`, and return to root).

### 3.2 FilePanel Drive Combo Path Synchronization

In `src/atbcmder/ui/file_panel.py`:
- Add `_sync_drive_combo_to_path(self, path: str) -> None`:
  Iterate through `drive_combo` items, finding the item whose `itemData` has the longest matching prefix of `path`.
  Update `drive_combo.setCurrentIndex(best_idx)` with `blockSignals(True)` to prevent feedback loops.
- Call `_sync_drive_combo_to_path(path)` inside `_update_drive_info(path)` so that any tab navigation or path change updates the drive selector combo.

## 4. Test Strategy

1. `tests/test_demo_drive_navigation.py`:
   - Test Act 4 curriculum structure: check all actions exist with valid dwell times, bilingual banners, and shortcuts.
   - Test execution of each action in Act 4 on a mocked or real `MainWindow`.
   - Test `FilePanel._sync_drive_combo_to_path` for Root, Home, and subdirectory paths.
   - Test `_on_drive_combo_changed` index navigation and capacity updates.
2. Full test suite regression run:
   - Run `pytest tests/` via conda environment `ATBCmder` to confirm all 2,300+ tests pass with zero regressions.

## 5. Implementation Task List

- [x] Task 1: Design Drive Navigation Choreography & Synchronization Contract
- [x] Task 2: Implement `_sync_drive_combo_to_path` in `FilePanel` to automatically sync drive selector with active path
- [x] Task 3: Enhance `scripts/record_demo.py` Act 4 with drive combo popup, multi-volume switching, drive capacity highlighting, and quick navigation buttons
- [x] Task 4: Unit & integration tests for drive switching choreography and `FilePanel` synchronization (`tests/test_demo_drive_navigation.py`)
- [x] Task 5: Run full test suite to ensure zero regressions
- [x] Task 6: Audit with `grill-me` (stress-test and verification)
