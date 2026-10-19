# Technical Specification: Bottom Command Line Execution & System Terminal Launch (Issue #63)

## 1. Overview & Objectives

In ATBCmder's main window, the bottom command line edit (`cmd_edit`) serves as a unified command console. When a user enters standard shell commands (such as `ls -la`, `git status`, `npm test`, `code .`) and presses Enter, ATBCmder should:
1. Accurately distinguish shell commands from semantic search queries.
2. Resolve the active panel's current working directory (handling local directories, paths with spaces/special characters, and VFS network/archive mounts).
3. Awaken the system terminal (macOS Terminal.app, iTerm2, or custom terminal emulators like Ghostty/Alacritty/kitty; Windows cmd/PowerShell; Linux bash/terminal).
4. Automatically `cd` into the resolved working directory and execute the user's command.
5. Keep the terminal interactive and open after command execution without auto-closing.
6. Provide seamless fallback to a temporary self-deleting script executed via `/usr/bin/open` if macOS AppleScript / Automation permissions are denied, missing, or timed out.
7. Seamlessly handle pure `cd <path>` navigation directly within the dual-pane file manager without launching an external terminal, resolving the previous bug where `model.navigate_to()` returning `None` caused false `cd: directory not found` messages.
8. Maintain command history and completion state, returning focus to the active file panel immediately.

---

## 2. Architecture & Design Decisions

### 2.1 Intent Routing in `MainWindow._execute_cmd`
- **Semantic Mode**: Activated ONLY if:
  - `_semantic_input_active` is explicitly `True` (e.g. user pressed `/` shortcut in panel), OR
  - Input starts with prefix `/`, `//`, or `?`, OR
  - Input matches exact `/help` or `/history` special commands.
- **Internal Commands**: Inputs starting with `cm_` check `CommandRegistry` and execute internally.
- **Panel Navigation (`cd`)**: Pure `cd` commands (detected via `_looks_like_cd_only`) are handled by `navigate_to` on the active panel model. If destination exists (`os.path.isdir(dest)` or starts with `vfs://`), call `model.navigate_to(dest)`, clear `cmd_edit`, and return focus to panel. Otherwise show error hint.
- **Shell Commands**: All other inputs are treated as shell commands:
  - Added to `_cmd_history` and persisted via `_cmd_history.save()`.
  - Semantic completion popup is hidden and candidate cleared.
  - Active panel's directory is resolved via `resolve_terminal_cwd(model.current_path)`. Any status message (e.g. VFS unmounted fallback) is displayed in the panel status area.
  - `open_terminal_and_run(cmd, cwd, terminal_tool)` is called.
  - `cmd_edit` is cleared and keyboard focus is returned to the active file panel.

### 2.2 Terminal Awakening Logic in `src/atbcmder/platform/terminal.py`
- **macOS Execution Hierarchy**:
  1. If running under macOS App Sandbox (`is_sandboxed()`), immediately use `_open_terminal_macos_tempscript`.
  2. If custom terminal app is neither Terminal nor iTerm (e.g., Ghostty, Alacritty, kitty, WezTerm): use `_open_terminal_macos_tempscript(command, work_dir, app)` via `/usr/bin/open -a <app>`.
  3. If iTerm: attempt AppleScript via `/usr/bin/osascript`. Check execution outcome with timeout protection; on failure/timeout, fall back to `_open_terminal_macos_tempscript`.
  4. If Terminal.app: attempt AppleScript (`tell application "Terminal" ... do script ...`). Use subprocess check with timeout; if osascript fails (permission denied -1743, syntax error, or timeout), fall back to `_open_terminal_macos_tempscript`.
- **Interactive Retention**:
  - AppleScript `do script` maintains the shell prompt in Terminal.app.
  - `_open_terminal_macos_tempscript` appends `exec "${SHELL:-/bin/bash}"` at the end of the script, ensuring the terminal stays open and interactive even after command completion or failure.
  - Linux uses `exec bash`.
  - Windows uses `cmd.exe /K`.

---

## 3. Edge Cases & Error Handling

1. **Path Quoting & Escaping**:
   - Working directories containing spaces, unicode characters, single or double quotes, and shell metacharacters must be safely quoted using `shlex.quote(work_dir)`.
2. **AppleScript Permission Denial / Headless Hangs**:
   - `osascript` can block indefinitely if macOS displays a TCC permission modal or if running in a headless/CI environment. We enforce a timeout on the AppleScript process communication and fall back to the temp-script approach.
3. **Compound `cd` Commands**:
   - Commands like `cd /tmp && ls` or `cd dir; make` are compound commands and must open an external terminal rather than triggering panel navigation.
4. **VFS Paths**:
   - SMB shares mapped under `/Volumes` are resolved to local mount points; unmounted VFS paths fall back to the user's home directory with an informative status message.
5. **i18n Compliance**:
   - All user-facing strings (e.g. error dialogs, status hints) use `tr()` or `safe_tr()`.

---

## 4. Verification Plan

1. **Unit Tests**:
   - Verify `_open_terminal_macos` handles custom apps (Ghostty/kitty) via tempscript.
   - Verify AppleScript failure/timeout fallback to tempscript.
   - Verify pure `cd` navigation correctly navigates panel and clears edit without false error.
   - Verify shell commands with spaces in directory run with proper escaping.
   - Verify focus returns to active file panel after shell command execution.
2. **Full Regression**:
   - Run `tests/test_cmdline_commands.py` and `tests/test_terminal_launcher.py`.
   - Run overall test suite `pytest tests/`.
