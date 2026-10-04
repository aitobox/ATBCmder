# Issue 37 Implementation Plan: Demo Script Directory Hotlist Bookmarks & Breadcrumb Bar Showcase

## Plan Overview
Implement Act 9 in `scripts/record_demo.py` showcasing ATBCmder's Directory Hotlist (⌘D), Navigation History popup, and interactive `BreadcrumbBar` path navigator.

## Step 1: FilePanel Method Enhancements
File: `src/atbcmder/ui/file_panel.py`
- Modify `_show_bookmarks_menu(self) -> HotlistPopup | None`:
  - Return `self._hotlist_popup` so callers can programmatically interact with it.
- Modify `_show_history_popup(self, non_blocking: bool = False) -> QMenu | None`:
  - Add parameter `non_blocking: bool = False`.
  - When `non_blocking` is True, invoke `menu.popup(...)` instead of `menu.exec(...)`.
  - Return `menu`.

## Step 2: Act 9 Choreography in `scripts/record_demo.py`
File: `scripts/record_demo.py`
- Define `run_act_9()`:
  - `Act 9.1`: Overview banner for Directory Hotlist (`cm_DirHotList` / ⌘D).
  - `Act 9.2`: Open `_show_bookmarks_menu()`, filter search text ("Doc" or "Download"), select item in `list_widget`.
  - `Act 9.3`: Close hotlist popup cleanly.
  - `Act 9.4`: Open `_show_history_popup(non_blocking=True)`, dwell for capture, dismiss menu.
  - `Act 9.5`: Interactive BreadcrumbBar: click a parent segment button in `breadcrumb_bar` to navigate up.
  - `Act 9.6`: Direct path edit mode: call `enable_edit_mode()`, dwell to show path line edit, then `disable_edit_mode()`.
  - `Act 9.7`: Restore panels to original demo working directories.
- Add `(9, run_act_9)` to `acts` list in `build_curriculum`.
- Update `parser.add_argument("--act", ... choices=[1, 2, 3, 4, 5, 6, 7, 8, 9], help="Record only a specific act (1-9)")`.

## Step 3: Test Implementation
File: `tests/test_demo_hotlist_breadcrumb.py`
- Test curriculum generation for Act 9 (`act_filter=9`).
- Test bilingual banners and shortcut keys.
- Test `_show_bookmarks_menu` returns `HotlistPopup` and filters items.
- Test `_show_history_popup(non_blocking=True)` opens without blocking.
- Test `BreadcrumbBar` segment navigation and edit mode toggle.

## Step 4: Verification & Stress Testing
- Run `pytest tests/test_demo_hotlist_breadcrumb.py`.
- Run `scripts/record_demo.py --act 9 --speed 10.0 --no-countdown --auto-exit`.
- Verify clean non-blocking teardown and zero regressions.
