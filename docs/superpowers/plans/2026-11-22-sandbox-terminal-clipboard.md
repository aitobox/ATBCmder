# Mac App Store Sandboxed Terminal Handoff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix Semantic Command Bar and Lua `ExecuteOnTerminal` terminal launches in Mac App Store App Sandbox builds by copying the command verbatim to the clipboard and opening the terminal at the resolved directory via `/usr/bin/open -a <terminal> <cwd>`, while verifying `/usr/bin/open` exit codes and cleaning up failed temp scripts on non-sandboxed macOS.

**Architecture:** `src/atbcmder/platform/terminal.py` exposes `uses_sandbox_terminal_clipboard()`, `_copy_text_to_clipboard()`, `_run_macos_open()`, and `_open_terminal_macos_sandbox_clipboard()`, routing sandboxed macOS calls from both `_open_terminal_prefilled` and `_open_terminal_macos` away from `.sh` script launching. `src/atbcmder/ui/main_window_navigation.py` surfaces the `⌘V` + `Return` guidance in the status bar, all 31 locale catalogs are synced and compiled, and unit/compliance tests pin the behavior.

**Tech Stack:** Python 3.12+, PySide6 (`QApplication.clipboard()`, `QThread`), `/usr/bin/open`, `/usr/bin/pbcopy`, pytest, ruff, gettext `.po`/`.mo`.

**Spec:** [2026-11-22-sandbox-terminal-clipboard-design.md](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-11-22-sandbox-terminal-clipboard-design.md)

## Global Constraints

- Do NOT modify `scripts/entitlements.mas.plist` or add sensitive AppleEvent/script entitlements.
- Do NOT create `.sh`, `.command`, or `.terminal` files when `sys.platform == "darwin" and is_sandboxed()`.
- Keep `open_terminal_and_run(command, work_dir="", terminal_app="", auto_execute=True) -> bool` backward-compatible.
- All new functions must carry Python 3.12+ type annotations and pass `ruff check src`.
- All new UI strings must use `tr()` and be translated and compiled across all 31 `.po`/`.mo` catalogs.
- Do NOT commit changes to git or modify pre-existing untracked files outside this plan.

## Review Focus

1. Empty or non-existent `work_dir` in sandboxed mode -> falls back to `real_home()` instead of passing an invalid or empty path to `/usr/bin/open`.
2. Clipboard write failure -> aborts before opening Terminal and returns `False` so the UI displays `"Failed to launch terminal"` instead of a misleading `⌘V` prompt.
3. Non-GUI thread callers (e.g., Lua worker) -> skips `QApplication.clipboard()` when off the GUI thread and safely uses `/usr/bin/pbcopy`.
4. Non-zero exit code from `/usr/bin/open` (e.g., `-10820` or missing app) -> returns `False` and cleans up any temporary prefill directory or `.sh` script on non-sandboxed macOS.
5. Sandboxed macOS user with `tools/terminal_auto_execute = true` -> `_open_terminal_macos` still uses clipboard + directory handoff, and `MainWindow._execute_cmd` still shows the `⌘V` + `Return` status message.

---

### Task 1: Sandboxed Terminal Clipboard + Directory Launcher (`src/atbcmder/platform/terminal.py`)

**Files:**
- Modify: `src/atbcmder/platform/terminal.py:145-377`
- Test: `tests/test_terminal_launcher.py`, `tests/test_sandbox_review_compliance.py`

**Interfaces:**
- Consumes: `is_sandboxed() -> bool` (`atbcmder.platform.macos_sandbox`), `real_home() -> str` (`atbcmder.utils.path_utils`)
- Produces: `uses_sandbox_terminal_clipboard() -> bool`, `_copy_text_to_clipboard(text: str) -> bool`, `_run_macos_open(args: list[str], timeout: float = 5.0) -> bool`, `_open_terminal_macos_sandbox_clipboard(command: str, work_dir: str, terminal_app: str) -> bool`

- [x] **Step 1:** Add `uses_sandbox_terminal_clipboard()`, `_copy_text_to_clipboard()`, `_run_macos_open()`, and `_open_terminal_macos_sandbox_clipboard()`.
- [x] **Step 2:** Route `_open_terminal_prefilled()` and `_open_terminal_macos()` to `_open_terminal_macos_sandbox_clipboard()` when sandboxed on macOS.
- [x] **Step 3:** Update non-sandboxed `_open_terminal_prefilled()` and `_open_terminal_macos_tempscript()` to check `_run_macos_open()` and remove temp files on failure.
- [x] **Step 4:** Update and expand tests in `tests/test_terminal_launcher.py` and `tests/test_sandbox_review_compliance.py`.

---

### Task 2: Semantic Command Bar Status Prompt (`src/atbcmder/ui/main_window_navigation.py`)

**Files:**
- Modify: `src/atbcmder/ui/main_window_navigation.py:500-558`
- Test: `tests/test_cmdline_commands.py`

**Interfaces:**
- Consumes: `uses_sandbox_terminal_clipboard() -> bool` (`atbcmder.platform.terminal`)

- [x] **Step 1:** Check `uses_sandbox_terminal_clipboard()` before `not auto_execute` in `MainWindow._execute_cmd` and show `tr("Terminal opened and command copied. Press ⌘V, then Return to run it.")` (preserving any `hint_msg` prefix).
- [x] **Step 2:** Update and expand tests in `tests/test_cmdline_commands.py`.

---

### Task 3: Sync i18n Catalogs Across All 31 Locales

**Files:**
- Modify: `src/atbcmder/locale/atbcmder.pot`, `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.{po,mo}`

- [x] **Step 1:** Run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`.
- [x] **Step 2:** Populate idiomatic translations for all 31 locales and compile `.mo` files.
- [x] **Step 3:** Verify `.mo` resolution with `gettext.GNUTranslations`.

---

### Task 4: Final Verification

- [x] **Step 1:** Run targeted pytest suite (`test_terminal_launcher.py`, `test_cmdline_commands.py`, `test_sandbox_review_compliance.py`, `test_macos_sandbox.py`).
- [x] **Step 2:** Run `conda run -n ATBCmder ruff check src`.
- [x] **Step 3:** Verify `git status --short` and `git diff --stat`.
