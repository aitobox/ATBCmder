"""
Pre-fill (review-before-run) terminal launcher for ATBCmder.

Builds a self-cleaning launcher that opens the user's interactive shell in a
working directory with a command already typed on the prompt line, but NOT
executed: the user reviews it and presses Return. Used for sandboxed Mac App
Store builds, where running commands unattended is undesirable (issue #183).

Shell strategies:
- zsh: temporary ``ZDOTDIR`` whose ``.zshrc`` sources the user's own config and
  then pushes the command onto the ZLE buffer stack with ``print -rz``.
- bash >= 4: ``read -e -i`` pre-fills a readline prompt, then evaluates it.
- bash 3.2 (macOS /bin/bash): the command is added to history with a hint
  to recall it; other shells: the command is printed for copying.

The command text is stored verbatim in a UTF-8 file, so quotes, ``$`` and
non-ASCII characters are never re-quoted by the shell.
"""

from __future__ import annotations

import os
import shlex
import shutil
import tempfile

COMMAND_FILE = "command.txt"
LAUNCHER_FILE = "launch.sh"
BASH_RC_FILE = "bashrc"

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def parse_auto_execute(value: object, sandboxed: bool, platform: str = "") -> bool:
    """Resolve the ``tools/terminal_auto_execute`` setting.

    Booleans and common true/false strings are honoured; anything else
    (``None``, ``""``, ``"auto"``) defaults to False on macOS (darwin) or
    when sandboxed (pre-filling the command for review before running),
    and True on non-sandboxed Linux/Windows.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE_VALUES:
            return True
        if text in _FALSE_VALUES:
            return False
    import sys
    plat = platform or sys.platform
    if sandboxed or plat == "darwin":
        return False
    return True


def _zshenv(tmp_q: str) -> str:
    return "\n".join([
        "# ATBCmder pre-fill bootstrap: load the user's own .zshenv first.",
        "if [[ -n ${ATB_ORIG_ZDOTDIR_SET-} ]]; then ZDOTDIR=$ATB_ORIG_ZDOTDIR; else unset ZDOTDIR; fi",
        "unset ATB_ORIG_ZDOTDIR ATB_ORIG_ZDOTDIR_SET",
        '[[ -f "${ZDOTDIR:-$HOME}/.zshenv" ]] && source "${ZDOTDIR:-$HOME}/.zshenv"',
        "__atb_zdotdir_set=${+ZDOTDIR}",
        "__atb_zdotdir=${ZDOTDIR-}",
        # macOS /etc/zshrc_Apple_Terminal binds per-session history to ${ZDOTDIR:-$HOME}/.zsh_sessions.
        # Disable it during /etc/zshrc so it never binds to our temp ZDOTDIR (which is deleted at startup).
        "__atb_ssd_set=${+SHELL_SESSIONS_DISABLE}",
        "__atb_ssd=${SHELL_SESSIONS_DISABLE-}",
        "export SHELL_SESSIONS_DISABLE=1",
        # Keep our directory so zsh reads the .zshrc below.
        f"ZDOTDIR={tmp_q}",
        "",
    ])


def _zshrc(tmp_q: str) -> str:
    cmd_q = shlex.quote(COMMAND_FILE)
    return "\n".join([
        "# ATBCmder pre-fill bootstrap: restore ZDOTDIR, load the user's .zshrc, pre-fill.",
        "if (( __atb_zdotdir_set )); then ZDOTDIR=$__atb_zdotdir; else unset ZDOTDIR; fi",
        "unset __atb_zdotdir __atb_zdotdir_set",
        # Restore user's real HISTFILE (in case /etc/zshrc set it to temp ZDOTDIR)
        '[[ -n "$HISTFILE" && "$HISTFILE" == *atbcmder-prefill* ]] && HISTFILE="${ZDOTDIR:-$HOME}/.zsh_history"',
        # Restore user's SHELL_SESSIONS_DISABLE setting
        "if (( __atb_ssd_set )); then SHELL_SESSIONS_DISABLE=$__atb_ssd; else unset SHELL_SESSIONS_DISABLE; fi",
        "unset __atb_ssd __atb_ssd_set",
        '[[ -f "${ZDOTDIR:-$HOME}/.zshrc" ]] && source "${ZDOTDIR:-$HOME}/.zshrc"',
        # If running in Apple Terminal and session resume is not disabled, initialize it now
        # against the user's real home directory so .historynew and session state live there.
        'if [[ -z ${SHELL_SESSIONS_DISABLE-} && ${TERM_PROGRAM-} == "Apple_Terminal" && -r "/etc/zshrc_Apple_Terminal" ]]; then',
        '  source "/etc/zshrc_Apple_Terminal"',
        "fi",
        f"print -rz -- \"$(<{tmp_q}/{cmd_q})\"",
        f"command rm -rf -- {tmp_q}",
        "",
    ])


def _bashrc(tmp_q: str, hint: str) -> str:
    cmd_q = shlex.quote(COMMAND_FILE)
    return "\n".join([
        "# ATBCmder pre-fill bootstrap for bash.",
        '[[ -f "$HOME/.bashrc" ]] && source "$HOME/.bashrc"',
        f"__atb_cmd=\"$(<{tmp_q}/{cmd_q})\"",
        f"command rm -rf -- {tmp_q}",
        'history -s -- "$__atb_cmd"',
        "if (( BASH_VERSINFO[0] >= 4 )); then",
        "  if read -r -e -i \"$__atb_cmd\" -p '$ ' __atb_line; then",
        '    history -s -- "$__atb_line"',
        '    eval "$__atb_line"',
        "  fi",
        "  unset __atb_line",
        "else",
        f"  printf '%s\\n' {shlex.quote(hint)}",
        "fi",
        "unset __atb_cmd",
        "",
    ])


def _launcher(tmp_q: str, work_dir: str) -> str:
    lines = ["#!/bin/bash", f"__atb_dir={tmp_q}"]
    if work_dir:
        lines.append(f'cd {shlex.quote(work_dir)} 2>/dev/null || cd "$HOME"')
    lines += [
        "clear",
        '__atb_shell="${SHELL:-/bin/zsh}"',
        'case "${__atb_shell##*/}" in',
        "  zsh)",
        '    if [[ -n "${ZDOTDIR+x}" ]]; then export ATB_ORIG_ZDOTDIR_SET=1 ATB_ORIG_ZDOTDIR="$ZDOTDIR"; fi',
        '    ZDOTDIR="$__atb_dir" exec "$__atb_shell" -i',
        "    ;;",
        "  bash)",
        f'    exec "$__atb_shell" --rcfile "$__atb_dir/{BASH_RC_FILE}" -i',
        "    ;;",
        "  *)",
        # No history/pre-fill facility here: just show the command for copying.
        f"    printf '%s\\n\\n' \"$(<\"$__atb_dir/{COMMAND_FILE}\")\"",
        '    rm -rf -- "$__atb_dir"',
        '    exec "$__atb_shell"',
        "    ;;",
        "esac",
        "",
    ]
    return "\n".join(lines)


def build_prefill_launcher(command: str, work_dir: str, hint: str) -> str:
    """Create a private temp directory holding the pre-fill launcher.

    Args:
        command: Command text to place on the prompt line (kept verbatim).
        work_dir: Directory the shell starts in ("" keeps the default).
        hint: Message shown by bash < 4, which can only recall the command from history.

    Returns:
        Path of the executable launcher script (``bash`` syntax).

    Raises:
        OSError: If the temp files cannot be written.
    """
    tmp_dir = tempfile.mkdtemp(prefix="atbcmder-prefill-")
    try:
        tmp_q = shlex.quote(tmp_dir)
        files = {
            COMMAND_FILE: command,
            ".zshenv": _zshenv(tmp_q),
            ".zshrc": _zshrc(tmp_q),
            BASH_RC_FILE: _bashrc(tmp_q, hint),
            LAUNCHER_FILE: _launcher(tmp_q, work_dir),
        }
        for name, content in files.items():
            with open(os.path.join(tmp_dir, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
        launcher = os.path.join(tmp_dir, LAUNCHER_FILE)
        os.chmod(launcher, 0o700)
        return launcher
    except OSError:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
