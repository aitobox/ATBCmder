# Implementation Plan: Bottom Command Line Execution & System Terminal Launch (Issue #63)

## Task Breakdown

### Task 1: Refine `src/atbcmder/platform/terminal.py`
- Enhance `_open_terminal_macos`:
  - Directly route custom terminal apps (e.g. Ghostty, Alacritty, kitty, WezTerm) to `_open_terminal_macos_tempscript(command, work_dir, app)`.
  - For Terminal.app and iTerm2 AppleScript calls, monitor process outcome with timeout protection; on non-zero exit code, permission failure (-1743), or timeout, fall back to `_open_terminal_macos_tempscript`.
  - Ensure compatibility with unit test mocks (handling `MagicMock` return codes).
- Ensure `open_terminal_and_run` returns False and logs error when launch fails rather than crashing.

### Task 2: Fix Panel `cd` Navigation and Completion State in `MainWindow._execute_cmd`
- In `src/atbcmder/ui/main_window.py`:
  - Fix `is_cd_only` logic: check `os.path.isdir(dest) or dest.startswith("vfs://")` instead of relying on `model.navigate_to(dest)` return value (which is `None`).
  - Clear `cmd_edit` and return focus to active panel on successful directory navigation.
  - Reset `_semantic_completion` (hide popup) and clear `_semantic_candidate` when executing shell commands.
  - Show warning message if `open_terminal_and_run` returns `False`.

### Task 3: Unit Testing & Verification
- In `tests/test_terminal_launcher.py`:
  - Add test for custom terminal app routing (e.g., Ghostty, kitty) via tempscript.
  - Add test for AppleScript timeout / non-zero returncode fallback to tempscript.
  - Verify directory path quoting with spaces and special characters.
- In `tests/test_cmdline_commands.py`:
  - Add test verifying real `navigate_to` behavior when directory exists.
  - Verify `_semantic_completion` is hidden upon command execution.
- Run tests:
  ```bash
  PYTHONPATH=src pytest tests/test_cmdline_commands.py tests/test_terminal_launcher.py -v
  ```

### Task 4: Full Test Suite Regression
- Run full pytest suite:
  ```bash
  PYTHONPATH=src pytest tests/
  ```
