# Issue 37 Design Specification: Demo Script Directory Hotlist Bookmarks & Breadcrumb Bar Showcase

## 1. Overview & Objective

Enhance `scripts/record_demo.py` to demonstrate ATBCmder's fast navigation features:
1. **Directory Hotlist (⌘D)**: Floating `HotlistPopup` showing preset directory bookmarks, search filtering, and bookmark navigation.
2. **Navigation History**: Recent directory path history menu (`_show_history_popup` / `cm_DirHistory`).
3. **Interactive Breadcrumb Bar**: `MacBreadcrumbBar` path segments navigation and direct path edit mode.

## 2. Requirements & Acceptance Criteria

### 2.1 Scope & Functional Requirements
1. **Directory Hotlist Automation**:
   - Trigger `panel._show_bookmarks_menu()` non-modally.
   - Return the constructed `HotlistPopup` instance.
   - Demonstrate bookmark search filtering or list selection in `HotlistPopup`.
   - Close the popup cleanly.
2. **Navigation History Automation**:
   - Support `non_blocking=True` in `panel._show_history_popup()` using `menu.popup(...)`.
   - Display recent history items without blocking the demo runner thread.
   - Close/dismiss history menu cleanly.
3. **Interactive Breadcrumb Bar Automation**:
   - Access `panel.breadcrumb_bar` segments.
   - Simulate clicking a parent directory segment to navigate upwards.
   - Showcase path edit mode switching (`enable_edit_mode()` and `disable_edit_mode()`).
4. **HUD Overlay & Bilingual Hints**:
   - HUD indicates features in both English and Chinese with corresponding shortcut badges (`cm_DirHotList`, `cm_DirHistory`, `Breadcrumbs`).
5. **CLI Integration**:
   - Support `--act 9` in `scripts/record_demo.py`.

### 2.2 Acceptance Criteria
- [x] Automates popup display of `HotlistPopup` via hotlist button / shortcut ⌘D.
- [x] Demonstrates bookmark search and path navigation.
- [x] Demonstrates history menu and breadcrumb bar segment interaction.
- [x] HUD accurately displays feature descriptions in both English and Chinese.
- [x] Supports standalone `--act 9` invocation with `--auto-exit`.

## 3. Architecture & Technical Design

### 3.1 Choreography in `scripts/record_demo.py` (Act 9)

Act 9 curriculum sequence:
1. `Act 9.1`: Overview: Fast Navigation Tools (`cm_DirHotList` / `⌘D`).
2. `Act 9.2`: Directory Hotlist: Display `HotlistPopup`, showcase search filter / bookmarks list.
3. `Act 9.3`: Directory Hotlist: Navigate to bookmark path and close popup.
4. `Act 9.4`: Directory History: Display non-blocking recent path history popup menu.
5. `Act 9.5`: Breadcrumb Bar: Interactive path segment click to navigate up hierarchy.
6. `Act 9.6`: Breadcrumb Bar: Direct path edit mode toggle (`enable_edit_mode` -> `disable_edit_mode`).
7. `Act 9.7`: Restore original demo directory in panels.

### 3.2 Method Enhancements in `FilePanel`

In `src/atbcmder/ui/file_panel.py`:
- `_show_bookmarks_menu() -> HotlistPopup | None`: Return `self._hotlist_popup`.
- `_show_history_popup(non_blocking: bool = False) -> QMenu | None`:
  If `non_blocking` is True, use `menu.popup(...)` instead of `menu.exec(...)`. Return `menu`.

## 4. Test Strategy

1. `tests/test_demo_hotlist_breadcrumb.py`:
   - Test Act 9 curriculum structure and action sequence.
   - Test bilingual banner titles and shortcuts.
   - Test `_show_bookmarks_menu()` returns `HotlistPopup` and closes cleanly.
   - Test `_show_history_popup(non_blocking=True)` displays non-modally.
   - Test `BreadcrumbBar` segment click and edit mode toggle.
2. Regression testing:
   - Run `pytest tests/test_demo_hotlist_breadcrumb.py`.
   - Run live demo script with `--act 9 --speed 10.0 --no-countdown --auto-exit`.

## 5. Implementation Task List

- [x] Task 1: Design Directory Hotlist & Breadcrumb Demo Choreography & Automation Contract
- [x] Task 2: Enhance `_show_bookmarks_menu` (return popup) and `_show_history_popup` (add non_blocking option) in `FilePanel`
- [x] Task 3: Implement Act 9 in `scripts/record_demo.py` and update `--act` CLI choices
- [x] Task 4: Unit & integration tests in `tests/test_demo_hotlist_breadcrumb.py`
- [x] Task 5: Verify standalone demo execution with `--act 9 --auto-exit`
- [x] Task 6: Audit with `grill-me` (stress-test and verification)
