# Implementation Plan: Issue #62 - Fix Toolbar Config Overwrite

## Overview
Prevent cross-page overwrite of toolbar configuration in Preferences dialog, support granular toolbar saving, normalize children deserialization, provide fallback badge icon for commands without icons, implement `cmd_ConfigToolbars`, and add comprehensive automated tests.

---

## Proposed Tasks (TDD Order)

### Task 1: Write Automated Reproduction Tests for Multi-Page Toolbar Save & Children
- **Target File**: `tests/test_toolbar_options_save.py`
- **Actions**:
  - Test 1: Test `ToolbarItem` with `children=""` and `children=None` normalizes to `list`.
  - Test 2: Test `ToolbarManager.save(toolbar_name="main")` performs targeted update and does not overwrite other toolbars in `Config()`.
  - Test 3: Test `ToolbarOptionsPage` and `MiddleToolbarOptionsPage` saving sequentially in `OptionsDialog` does not overwrite changes made in `ToolbarOptionsPage`.
  - Test 4: Test fallback icon generation for internal commands without custom icon.
  - Test 5: Test `cmd_ConfigToolbars` switches to the Toolbar options page.
- **Verification**: Run `/opt/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_toolbar_options_save.py` and confirm expected failures on existing codebase.

### Task 2: Enhance `ToolbarItem` and `ToolbarManager`
- **Target File**: `src/atbcmder/core/toolbar_manager.py`
- **Actions**:
  - In `ToolbarItem.__post_init__`: ensure `self.children` is normalized to `list[ToolbarItem]` when passed a string, empty string, or None.
  - In `ToolbarManager`:
    - Add `_instance: Optional[ToolbarManager] = None` and `instance()` class method (with `reset_instance()`).
    - Update `save(self, toolbar_name: Optional[str] = None) -> None` to support targeted incremental updates when `toolbar_name` is provided.
- **Verification**: Run `/opt/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_toolbar_manager.py` to ensure existing tests pass.

### Task 3: Update `ToolbarEditorBase` and Options Pages
- **Target File**: `src/atbcmder/ui/options/page_toolbar.py`
- **Actions**:
  - In `ToolbarEditorBase.__init__`: accept optional `toolbar_mgr` and default to `ToolbarManager.instance()`.
  - In `ToolbarEditorBase.save_settings()`: call `self.toolbar_mgr.save(self.toolbar_name)`.
- **Verification**: Verify that `ToolbarOptionsPage` and `MiddleToolbarOptionsPage` both use the shared instance and save selectively.

### Task 4: Add Visual Fallback Icon for Icon-less Commands
- **Target File**: `src/atbcmder/ui/utils.py`
- **Actions**:
  - Add `generate_fallback_icon(text: str, size: int = 24) -> QIcon`.
  - In `get_action_icon(command_id, icon_name, size)`: if icon is empty / null and `command_id` is provided, return `generate_fallback_icon(command_id, size)`.
- **Verification**: Verify `get_action_icon("cm_Calculate")` returns a non-null `QIcon`.

### Task 5: Implement `MainWindow.cmd_ConfigToolbars`
- **Target File**: `src/atbcmder/ui/main_window.py`
- **Actions**:
  - Change `cmd_ConfigToolbars(self)` to `self.cmd_Options("Toolbar")`.
- **Verification**: Verify `cmd_ConfigToolbars` triggers `cmd_Options` with initial page "Toolbar".

### Task 6: Full Verification and Regression Testing
- **Actions**:
  - Run all toolbar tests: `/opt/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_toolbar*.py tests/test_middle_toolbar.py -v`
  - Run full repository test suite: `/opt/anaconda3/envs/ATBCmder/bin/python -m pytest tests/`
