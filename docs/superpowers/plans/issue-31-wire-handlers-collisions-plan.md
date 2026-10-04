# Implementation Plan: Wire Missing Command Handlers & Resolve Shortcut Collisions

- **Issue**: [#31](https://github.com/aitobox/ATBCmder/issues/31)
- **Status**: Planning
- **Date**: 2026-10-04

---

## Task 1: TDD Reproduction Tests (`tests/test_command_execution.py`)
- [ ] Create `tests/test_command_execution.py`.
- [ ] Add `test_no_default_shortcut_collisions`:
  - Inspect `CommandRegistry` and `HotkeyManager` across all contexts (`Main`, `FilePanel`, etc.).
  - Verify that no two commands share the exact same default shortcut sequence (1-to-1 mapping).
- [ ] Add `test_all_default_shortcut_commands_executable`:
  - For every command registered with a default shortcut in `CommandRegistry`, verify that `MainWindow` binds an implemented handler or provides a callable `cmd_*` method.
- [ ] Add `test_specific_command_executions`:
  - Test F7 (`cm_MkDir`), Ctrl+H (`cm_ShowHiddenFiles`), F11 (`cm_FullScreen`), Alt+D (`cm_Drives`), F1 (`cm_HelpContents`), Ctrl+X (`cm_CutToClipboard`).
- [ ] Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_command_execution.py` to observe failures (red state).

---

## Task 2: Eliminate Default Shortcut Collisions in `core/commands/`
- [ ] In `src/atbcmder/core/commands/operation_commands.py`:
  - `cm_CalculateChecksum`: change shortcuts to `[]` (keeps `Ctrl+X` exclusively for `cm_CutToClipboard`).
  - `cm_FileSearch`: change shortcuts to `[]` (standardizes `Ctrl+F` / `Meta+F` to `cm_Search`).
  - `cm_CompareFiles` and `cm_CompareByContent`: change shortcuts to `[]` (unifies `Meta+Shift+F12` on `cm_FileDiff`).
- [ ] In `src/atbcmder/core/commands/mark_commands.py`:
  - `cm_ClearAll`: change shortcuts to `[]` (keeps `Ctrl+L` for `cm_CalculateSpace`).
  - Clean up redundant invalid `Cmd+` strings in `cm_CopyToClipboard`, `cm_CutToClipboard`, `cm_PasteFromClipboard`, `cm_PasteAsMove`.
- [ ] In `src/atbcmder/core/commands/window_commands.py`:
  - `cm_CleanSystem`: change shortcuts to `[]` (keeps `Ctrl+Shift+C` for `cm_CopyFullNamesToClip`).
  - `cm_DiskUsageAnalyzer`: change shortcuts to `[]` (keeps `Ctrl+Shift+D` for `cm_SaveFavoriteTabs`).
  - `cm_ToggleBetweenPanels`: change shortcuts to `[]` (keeps `Tab` for `cm_SwitchPanel`).
  - `cm_NextTabCtrl`: change shortcuts to `[]` (keeps `Ctrl+Tab` for `cm_NextTab`).
  - `cm_PrevTabCtrl`: change shortcuts to `[]` (keeps `Ctrl+Shift+Tab` for `cm_PrevTab`).
- [ ] In `src/atbcmder/core/commands/network_commands.py`:
  - `cm_FTPConnect`: change shortcuts to `[]` (keeps `Ctrl+S` for `cm_QuickSearch`).
- [ ] In `src/atbcmder/core/commands/panel_commands.py`:
  - `cm_FocusSwap`: change shortcuts to `[]` (keeps `Tab` for `cm_SwitchPanel`).
  - `cm_DirHistory`: change shortcuts to `['Alt+Down', 'Ctrl+Down']` (removes `Alt+F8`).
  - `cm_ShowCmdLineHistory`: change shortcuts to `['Alt+F8']` (removes `Ctrl+Down`).
- [ ] In `src/atbcmder/core/commands/file_commands.py`:
  - `cm_Open`: change shortcuts to `['Enter']` (removes `Cmd+Down` to prevent collision with `Ctrl+Down`).
- [ ] In `src/atbcmder/core/commands/help_commands.py`:
  - `cm_HelpIndex`: change shortcuts to `[]` (keeps `F1` for `cm_HelpContents`).
- [ ] Verify collision test passes (`test_no_default_shortcut_collisions`).

---

## Task 3: Wire Missing Command Handlers in `MainWindow`
- [ ] In `src/atbcmder/ui/main_window.py`:
  - Implement `cmd_MkDir(self)` (delegates to `self.cmd_MakeDir()`).
  - Implement `cmd_ShowHiddenFiles(self)` (calls `self._toggle_show_hidden()`).
  - Implement `cmd_ShowSysFiles(self)` (calls `self._toggle_show_hidden()`).
  - Implement `cmd_CalculateChecksum(self)` (delegates to `self.cmd_ChecksumCalc()`).
  - Implement `cmd_VerifyChecksum(self)` (delegates to `self.cmd_ChecksumVerify()`).
  - Implement `cmd_FullScreen(self)` (toggles `self.showFullScreen()` / `self.showNormal()`).
  - Implement `cmd_Drives(self)` (delegates to `self.cmd_SrcOpenDrives()`).
  - Implement `cmd_ClearAll(self)` (delegates to `self.cmd_MarkUnmarkAll()`).
  - Implement `cmd_HelpContents(self)` (delegates to `self.cmd_HelpIndex()`).
  - Implement `cmd_FTPConnect(self)` (delegates to `self.cmd_NetworkConnect()`).
  - Implement `cmd_FileDiff(self)`, `cmd_CompareFiles(self)`, `cmd_CompareByContent(self)` (delegate to `self.cmd_CompareContents()`).
  - Implement `cmd_NextTabCtrl(self)` and `cmd_PrevTabCtrl(self)` (delegate to `self.cmd_NextTab()` and `self.cmd_PrevTab()`).
  - Implement `cmd_GoToFirst(self)`, `cmd_GoToLast(self)`, `cmd_GoToHome(self)`, `cmd_GoToRoot(self)`, `cmd_GoToParent(self)`.
  - Implement `cmd_FocusSwap(self)` and `cmd_ToggleBetweenPanels(self)`.
  - Bind all of the above in `_init_command_bindings` so `self.command_registry` marks them implemented.
- [ ] Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_command_execution.py` to confirm all tests pass (green state).

---

## Task 4: Full Test Suite & Quality Verification
- [ ] Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_hotkeys.py tests/test_command_execution.py tests/test_menu_shortcuts.py -v`.
- [ ] Run full test suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`.
- [ ] Advance state to `reviewing` and trigger `atb-github-code-reviewer`.
