# Design: Mac App Store Sandboxed Terminal Handoff (Clipboard + Directory Open)

## Problem & Root Cause

In Mac App Store (`com.apple.security.app-sandbox = true`) builds such as `/Applications/ATBCmder.app` (v2.8.0), clicking **Open Terminal** (`cmd_RunTerm`) works reliably, whereas entering a shell command in the bottom **Semantic Command Bar** (`MainWindow._execute_cmd`) fails silently to launch Terminal or hand over the command.

Investigation against the installed `/Applications/ATBCmder.app` bundle, its sandbox container (`~/Library/Containers/com.aitobox.atbcmder/Data/tmp/`), and macOS unified logs revealed three compounding causes:

1. **Direct LaunchServices failure (`kLSAppDoesNotClaimTypeErr`, `-10820`)**:
   - `cmd_RunTerm` invokes `open -a <terminal> <cwd>`, passing a directory (`public.directory`), which `Terminal.app` explicitly declares in `Info.plist` (`CFBundleTypeRole = Editor`).
   - `_open_terminal_prefilled` (and `_open_terminal_macos_tempscript` when `auto_execute=True` or called via Lua `DC.ExecuteOnTerminal`) creates `launch.sh` / `atbcmder-*.sh` (`public.shell-script`) and runs `/usr/bin/open -a Terminal <script.sh>`.
   - `/usr/bin/open` inherits the App Sandbox and routes through `CoreServicesUIAgent`, which checks whether the target app claims the document's UTI in `Info.plist` *(sandboxed callers only)*. `Terminal.app` does **not** claim `public.shell-script`, so LaunchServices rejects the launch with `NSOSStatusErrorDomain Code=-10820 "kLSAppDoesNotClaimTypeErr"`. Non-sandboxed local builds bypass this check, masking the failure during local development.
2. **Deeper sandbox restrictions rule out script/plist/AppleEvent workarounds**:
   - Every file written inside the App Sandbox container automatically receives `com.apple.quarantine` (verified via `xattr -lr`), which sandboxed apps cannot clear. Passing `.command` or `.terminal` files triggers Gatekeeper/quarantine blocks and attempts automated script execution restricted on modern macOS.
   - `Terminal.app`'s `Terminal.sdef` does not declare a scripting `access-group`, so `com.apple.security.scripting-targets` cannot be used, and `com.apple.security.temporary-exception.apple-events` targeting `com.apple.Terminal` faces near-certain Mac App Store Review rejection.
3. **Silent failure and temp directory leaks**:
   - `_open_terminal_prefilled` and `_open_terminal_macos_tempscript` spawned `subprocess.Popen(["/usr/bin/open", ...])` without checking the process exit code, swallowing `-10820`, showing a misleading success message in the status bar, and leaving orphaned `atbcmder-prefill-*` directories in `Data/tmp/`.

## Goals, Non-Goals, Anti-Goals & Constraints

### Goals
1. In macOS App Sandbox builds (`sys.platform == "darwin" and is_sandboxed()`), launching a shell command from the Semantic Command Bar (or Lua `ExecuteOnTerminal`) reliably opens the configured terminal at the resolved working directory (`cwd`), copies the exact command text to the system clipboard, and shows a clear status bar prompt guiding the user to press `⌘V` and `Return`.
2. Fix the analogous broken `.sh` temp-script route in `_open_terminal_macos` under App Sandbox (`auto_execute=True` or Lua `ExecuteOnTerminal`).
3. Verify `/usr/bin/open` exit codes across both sandboxed and non-sandboxed macOS launch paths, logging failures and cleaning up any temporary pre-fill directory/script on error.

### Non-Goals
- Do **not** implement the optional `NSUserScriptTask` user-installed helper script flow (Approach B) in this change; it can be added later as an enhancement if needed.
- Do **not** alter non-sandboxed macOS (`ZDOTDIR` + `print -rz` pre-fill), Linux, or Windows terminal launch behavior, except for checking `/usr/bin/open` exit codes and cleaning up failed temp launchers on macOS.

### Anti-Goals
- Do **not** add `com.apple.security.temporary-exception.apple-events` or weaken `scripts/entitlements.mas.plist`.
- Do **not** create `.sh`, `.command`, or `.terminal` files inside the App Sandbox.
- Do **not** swallow `/usr/bin/open` non-zero exit codes or leave orphaned temp directories behind when `open` fails.

### Constraints
- 100% compliant with Mac App Store App Sandbox & App Review guidelines.
- Keep `open_terminal_and_run(command, work_dir="", terminal_app="", auto_execute=True) -> bool` backward-compatible.
- All user-visible strings wrapped in `tr()` with accurate translations across all 31 locale catalogs.

## Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Approach A (Selected)** | Under macOS App Sandbox, copy command verbatim to clipboard (`QApplication.clipboard` on GUI thread / `/usr/bin/pbcopy` fallback) and launch terminal at resolved directory via `/usr/bin/open -a <app> <target_dir>`. | Zero new entitlements, zero user setup, 100% App Store safe, works with Terminal.app, iTerm2, Ghostty, Warp, etc. Costs one `⌘V` paste + Return in Terminal and overwrites clipboard. | **Adopted** |
| **Approach B (Deferred)** | Approach A fallback plus optional `NSSavePanel` onboarding to install a user script into `~/Library/Application Scripts/com.aitobox.atbcmder/` invoked via `NSUserUnixTask`/`NSUserAppleScriptTask`. | Allows true prompt pre-fill inside sandbox once installed, but adds onboarding UX, PyObjC plumbing, and Automation prompt complexity. | **Deferred** |
| **Rejected** | `.command`/`.terminal` files, `temporary-exception.apple-events`, or running external commands in embedded `TerminalWidget`. | Blocked by `com.apple.quarantine`/Gatekeeper, App Store rejection, or sandbox inheritance breaking `git`/`brew`/`ssh`. | **Rejected** |

## Component Design

### 1. `src/atbcmder/platform/terminal.py`
- `uses_sandbox_terminal_clipboard() -> bool`: returns `sys.platform == "darwin" and is_sandboxed()`.
- `_copy_text_to_clipboard(text: str) -> bool`:
  - Uses `QApplication.instance().clipboard().setText(text)` when `QApplication.instance()` exists and `QThread.currentThread() == app.thread()`.
  - Falls back to `subprocess.run(["/usr/bin/pbcopy"], input=text.encode("utf-8"), ...)` on macOS (e.g. headless or background/Lua threads). Logs errors and returns `False` if clipboard write fails.
- `_run_macos_open(args: list[str], timeout: float = 5.0) -> bool`:
  - Launches `/usr/bin/open` with captured `stdout`/`stderr`, waits up to `timeout` seconds, treats `returncode == 0` (or mocked non-`int` `MagicMock` returncodes in tests) or `TimeoutExpired` as `True`, and logs warnings + returns `False` on non-zero exit codes.
- `_open_terminal_macos_sandbox_clipboard(command: str, work_dir: str, terminal_app: str) -> bool`:
  - Copies `command` verbatim to the clipboard before launching the external terminal; aborts with `False` if clipboard write fails.
  - Resolves `target_dir`: uses `work_dir` if non-empty and an existing directory, otherwise falls back to `real_home()` if existing, otherwise launches `/usr/bin/open -a <app>` without a directory arg.
  - Calls `_run_macos_open(["/usr/bin/open", "-a", app, ...])`.
- `_open_terminal_prefilled` & `_open_terminal_macos`:
  - When `uses_sandbox_terminal_clipboard()` / `is_sandboxed()` on `darwin` is `True`, route directly to `_open_terminal_macos_sandbox_clipboard` without creating any temp files.
  - Non-sandboxed macOS `_open_terminal_prefilled` and `_open_terminal_macos_tempscript` use `_run_macos_open(...)` and delete the temp launcher directory / `.sh` script on failure.

### 2. `src/atbcmder/ui/main_window_navigation.py`
- In `MainWindow._execute_cmd`:
  - Check `uses_sandbox_terminal_clipboard()` before `not auto_execute`, so even if a sandboxed macOS user sets `tools/terminal_auto_execute = true`, the status bar still displays:
    `tr("Terminal opened and command copied. Press ⌘V, then Return to run it.")`
  - Preserve any VFS working-directory hint prefix (`f"{hint_msg} {clipboard_msg}"`).

### 3. i18n & Testing
- Extract new status string via `python -m scripts.sync_catalogs`, populate idiomatic translations across all 31 `.po` catalogs, and recompile `.mo` files.
- Update and expand unit/compliance tests in `tests/test_terminal_launcher.py`, `tests/test_sandbox_review_compliance.py`, and `tests/test_cmdline_commands.py`.
