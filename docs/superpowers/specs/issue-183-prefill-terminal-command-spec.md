# Spec: Issue #183 — Pre-fill command in terminal without auto-executing (sandboxed builds)

## Problem
In Mac App Store sandboxed builds, Semantic Commander shell commands are run unattended in Terminal.
The command should instead be placed on the terminal prompt line, waiting for the user to press Return.

## Design decisions
1. `open_terminal_and_run(command, work_dir, terminal_app, auto_execute=True)`. Default keeps existing
   behaviour for all other callers (scripting API).
2. `resolve_terminal_auto_execute(value)` resolves `tools/terminal_auto_execute`:
   unset/empty/"auto" → `not is_sandboxed()`; booleans and "true"/"false"/"1"/"0"/"yes"/"no" are honoured.
3. Pre-fill launcher (`build_prefill_launcher`) writes a private temp directory (0700) containing:
   - `launch.sh` (bash): `cd` to the work dir, then dispatch on the user's `$SHELL`.
   - **zsh** (macOS default): `exec env ZDOTDIR=<tmp> zsh -i`. The temporary `.zshenv` sources the user's
     own `.zshenv` (remembering any `ZDOTDIR` it sets) and `.zshrc` restores the user's `ZDOTDIR`, sources
     the user's `.zshrc`, then runs `print -z -- "$cmd"`, which pushes the command onto ZLE's buffer stack —
     it appears on the first prompt with the cursor at the end, without a newline. The temp dir is removed.
     (The issue's `zsh -c 'print -z …; exec zsh'` idea does not work: the buffer stack dies with `exec`.)
   - **bash**: `exec bash --rcfile <tmp>/bashrc -i`; the rcfile sources `~/.bashrc`, uses
     `read -e -i` pre-fill on bash ≥ 4, otherwise (macOS bash 3.2) adds the command to history
     (`history -s`) and prints a hint to press ↑ then Return.
   - **other shells**: print the command and a hint, then `exec "$SHELL"`.
   The command text is stored in a separate UTF-8 file and read verbatim, so quotes, `$`, spaces and
   non-ASCII never need shell re-quoting.
4. macOS: launched with `/usr/bin/open -a <app> launch.sh` (no AppleEvents ⇒ no sandbox denials).
   Linux: `<term> -e bash launch.sh`. Windows: `cmd /K` at the cwd (no pre-fill facility); command echoed.
5. `MainWindow._execute_cmd` resolves the mode from config, passes `auto_execute`, and shows
   "Command placed in Terminal. Press Return to run it." on success. History is recorded as before.
6. i18n: new string added to `.pot` and all locales via `scripts/update_issue183_i18n.py`.

## Edge cases
- Paths with spaces/quotes/non-ASCII: `cd` uses `shlex.quote`; command never re-quoted.
- User `.zshenv` changing `ZDOTDIR`: captured and restored.
- Missing user rc files: guarded by `[[ -f ]]`.
- Temp-dir creation failure: logged, returns `False` → "Failed to launch terminal" message.
- Multi-line commands: kept verbatim (zsh/bash buffers accept them).

## Task list
- [x] Task 1: Spec & plan
- [x] Task 2: Tests for auto-execute resolution and pre-fill launcher (TDD)
- [x] Task 3: Implement pre-fill launcher + `auto_execute` parameter in `platform/terminal.py`
- [x] Task 4: Integrate in `MainWindow._execute_cmd` with status hint + config default
- [x] Task 5: i18n for the new status string
- [x] Task 6: Real pty verification of zsh pre-fill; full test suite pass
- [x] Task 7: grill-me audit

## Verification notes
- Real pty run (macOS, /bin/zsh 5.9): command is not executed before Return; after Return it runs in a
  work dir containing spaces, quotes and CJK characters; the user's `.zshrc` is loaded; `ZDOTDIR` is
  restored (unset, or the user's own value); temp files are removed. Covered by
  `test_prefill_zsh_waits_for_return`.
- macOS /bin/bash 3.2: history fallback verified (↑ then Return runs the command).
- bash ≥ 4 `read -e -i` branch: not available on this machine; covered only by content assertions.
- grill-me audit: found the VFS cwd hint being overwritten by the new status message → now merged.
