# Task: Elevation (sudo/kdesu/UAC)

## Overview

Implement privilege elevation for file operations that require administrator/root access — copying to system directories, modifying protected files, etc. The file manager should detect permission failures and offer to retry with elevated privileges.

## Status

🔴 HIGH Priority | Not Started

## Requirements

### Functional
1. **sudo (Linux/macOS)** — re-run file operations via `sudo` using `pkexec`/`kdesu`/`sudo -A` depending on desktop environment
2. **UAC (Windows)** — re-launch with `runas` / ShellExecute `runas` for privileged operations
3. **Elevation Prompt** — when a file operation fails with EACCES/EPERM, show a dialog: "This operation requires administrator privileges. Retry with elevated access?"
4. **Elevated Helper** — a separate process (CLI script) that performs the actual operation with elevated rights, reports result back via stdout/return code
5. **Graceful Fallback** — if elevation tool is unavailable, show clear error message
6. **Operation Log** — log all elevated operations separately for audit

### Non-Functional
- Security — never store passwords; delegate auth to the OS (polkit/sudoers/askpass)
- Minimal — only the specific operation runs elevated, not the whole app
- Cross-platform detection — auto-detect the best elevation method per OS

## Architecture

### New Module

```
src/atbcmder/core/elevation.py
```

Or new package:

```
src/atbcmder/elevation/
├── __init__.py
├── base.py         # Abstract Elevator base
├── sudo_elevator.py    # Linux/macOS: pkexec, sudo -A, kdesu
├── windows_elevator.py # Windows: ShellExecute runas
├── helper_script.py    # The CLI that actually does the op (installed to bin/)
└── dialog.py           # Qt "retry elevated?" dialog
```

### Flow

```
file_ops.copy(src, dst) → EACCES
  → elevation.prompt("Copy needs admin rights")
    → user clicks "Elevate"
      → elevator.run("python helper.py copy src dst")
        → helper runs as root/admin
        → writes result to stdout pipe
      → UI receives result (success/failure details)
```

## Implementation Plan

### Phase 1: Elevation Framework (1 session)
1. Create `ElevatorBase` abstract class
2. Implement `SudoElevator` — uses `pkexec` on Linux, `osascript` with `with administrator privileges` on macOS
3. Implement `WindowsElevator` — ShellExecute `runas` with a temporary VBScript launcher
4. Add `detect_elevation_method()` — auto-select based on platform and available tools
5. Write the `elevated_helper.py` script that accepts a verb + args, performs the op, outputs JSON result

### Phase 2: Integration (1 session)
6. Create `ElevationDialog` (QMessageBox-style: "Need admin rights. Retry?")
7. Hook into `file_ops.py` — wrap system calls that may fail with permission errors
8. Add retry-with-elevation logic in `FileOperationThread`

### Phase 3: Polish (1 session)
9. Test on macOS (already primary target)
10. Add `Run as Administrator` context menu item
11. Add config option: "Always elevate when needed" / "Never elevate" / "Prompt"

## Dependencies

None beyond stdlib. On Linux requires `pkexec` (polkit) or `sudo`; on Windows uses Shell32.

## Files Affected

- `src/atbcmder/core/elevation.py` — new file
- `src/atbcmder/core/file_ops.py` — wrap EACCES/EPERM calls
- `src/atbcmder/core/file_ops_thread.py` — retry logic
- `src/atbcmder/core/platform_info.py` — elevation method detection
- `src/atbcmder/ui/main_window.py` — "Run as admin" menu action

## Testing

- Mock-based tests for elevator detection
- Integration test on macOS: attempt copy to `/System` and verify prompt appears
- Unit test for `elevated_helper.py` argument parsing and result format
- Test with polkit mock (Linux) / AuthAuthorization (macOS)
