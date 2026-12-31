"""
Terminal launcher and directory resolution for ATBCmder.

Supports launching external terminals on macOS, Windows, and Linux,
executing commands within the terminal (keeping it open for interactive use),
and resolving VFS paths (such as SMB network shares mounted under /Volumes)
to local directories.
"""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from collections.abc import Callable
from typing import Optional

from ..core.i18n import safe_tr, tr
from ..platform.macos_sandbox import is_sandboxed
from ..platform.terminal_prefill import build_prefill_launcher, parse_auto_execute
from ..utils.path_utils import expand_user, real_home
from ..vfs.base_network import parse_vfs_url, split_chained_vfs

logger = logging.getLogger(__name__)


def _get_volumes_dir() -> str:
    """Return the base mount directory for macOS volumes."""
    return "/Volumes"


def resolve_terminal_cwd(path: str) -> tuple[str, Optional[str]]:
    """Resolve a filesystem path or VFS URI to a local directory for terminal execution.

    Returns:
        tuple[str, Optional[str]]: (resolved_local_dir, optional_status_message)
    """
    home = real_home()

    if not path or not path.strip():
        return home, None

    clean_path = path.strip()

    # 1. Check if it is a local filesystem path
    if not clean_path.startswith("vfs://"):
        if os.path.isdir(clean_path):
            return os.path.abspath(clean_path), None
        if os.path.isfile(clean_path):
            return os.path.dirname(os.path.abspath(clean_path)), None

        # Check existing parent for non-existent path
        p = Path(expand_user(clean_path))
        for parent in [p] + list(p.parents):
            if parent.is_dir():
                return str(parent.resolve()), None
        return home, None

    # 2. VFS URI handling
    # Case 2a: Archive VFS (e.g. vfs://zip:///sub::/path/to/archive.zip)
    if chain := split_chained_vfs(clean_path):
        target = chain[2]
        if os.path.exists(target):
            archive_dir = os.path.dirname(os.path.abspath(target))
            if os.path.isdir(archive_dir):
                return archive_dir, tr("VFS archive path: opening terminal at archive location.")

    # Case 2b: Network VFS (e.g. vfs://smb://share@host/ShareName/subfolder/)
    parsed = parse_vfs_url(clean_path)
    if parsed is not None:
        segments = [s for s in parsed.path.split("/") if s]
        if segments:
            share_name = segments[0]
            subpath = os.path.join(*segments[1:]) if len(segments) > 1 else ""

            # On macOS, mounted shares typically reside under /Volumes/<ShareName>
            volumes_base = _get_volumes_dir()
            if os.path.isdir(volumes_base):
                candidate = os.path.join(volumes_base, share_name)
                if os.path.isdir(candidate):
                    target = os.path.join(candidate, subpath) if subpath else candidate
                    if os.path.isdir(target):
                        return os.path.abspath(target), None
                    return os.path.abspath(candidate), None

                # Fallback: case-insensitive or prefix match in volumes
                try:
                    for vol in os.listdir(volumes_base):
                        if vol.lower() == share_name.lower() or vol.lower().startswith(share_name.lower()):
                            candidate = os.path.join(volumes_base, vol)
                            if os.path.isdir(candidate):
                                target = os.path.join(candidate, subpath) if subpath else candidate
                                if os.path.isdir(target):
                                    return os.path.abspath(target), None
                                return os.path.abspath(candidate), None
                except OSError as err:
                    logger.debug("Error listing volumes directory: %s", err)

        msg = safe_tr("VFS path '%s' is not mounted locally; opened terminal in Home directory.", clean_path)
        return home, msg

    # Fallback for any other VFS path
    msg = safe_tr("VFS path '%s' is not mounted locally; opened terminal in Home directory.", clean_path)
    return home, msg


def _looks_like_cd_only(cmd: str) -> tuple[bool, str]:
    """Return (True, path) if cmd is purely 'cd <path>' with no compound operators.

    Compound operators like &&, ||, ;, |, > make it a shell pipeline that should
    run in a terminal, not a panel navigation. Matching outer quotes around the
    path argument are stripped.
    """
    stripped = cmd.strip()
    if stripped == "cd":
        return True, ""
    if not (stripped.startswith("cd ") or stripped.startswith("cd\t")):
        return False, ""
    path_part = stripped[2:].strip()
    if not path_part:
        return True, ""

    quote_char = (
        path_part[0]
        if len(path_part) >= 2 and path_part[0] == path_part[-1] and path_part[0] in ("'", '"')
        else ""
    )
    if quote_char and quote_char not in path_part[1:-1]:
        inner = path_part[1:-1]
        if quote_char == '"' and any(op in inner for op in ("$(", "`")):
            return False, ""
        return True, inner

    # Reject compound commands or unbalanced/multiple quoted segments
    for op in ("&&", "||", ";", "|", ">", "<", "$(", "`", '"', "'"):
        if op in path_part:
            return False, ""
    return True, path_part


def resolve_terminal_auto_execute(value: object = None) -> bool:
    """Resolve the ``tools/terminal_auto_execute`` setting.

    Unset / ``"auto"`` means: pre-fill on macOS and sandboxed builds (issue #183),
    auto-execute immediately on non-sandboxed Linux/Windows.
    """
    return parse_auto_execute(value, is_sandboxed(), sys.platform)


def uses_sandbox_terminal_clipboard() -> bool:
    """Return True when macOS App Sandbox requires directory-open + clipboard handoff."""
    return sys.platform == "darwin" and is_sandboxed()


def _copy_text_to_clipboard(text: str) -> bool:
    """Copy command text verbatim to the system clipboard."""
    try:
        from PySide6.QtCore import QThread
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None and QThread.currentThread() == app.thread():
            clipboard = app.clipboard()
            if clipboard is not None:
                clipboard.setText(text)
                return True
    except Exception as exc:
        logger.debug("Qt clipboard unavailable (%s); trying platform fallback.", exc)

    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["/usr/bin/pbcopy"],
                input=text.encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0:
                return True
            stderr_raw = getattr(proc, "stderr", b"")
            stderr = (
                stderr_raw.decode(errors="replace").strip()
                if isinstance(stderr_raw, bytes)
                else str(stderr_raw or "")
            )
            logger.warning("pbcopy exited with code %s (%s).", proc.returncode, stderr)
            return False
        except Exception as exc:
            logger.error("Failed to copy terminal command via pbcopy: %s", exc)
            return False

    return False


def _run_macos_open(args: list[str], timeout: float = 5.0) -> bool:
    """Run ``/usr/bin/open`` and verify it did not fail immediately."""
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        res = proc.communicate(timeout=timeout) if hasattr(proc, "communicate") else None
        stderr = res[1] if isinstance(res, (tuple, list)) and len(res) > 1 else b""
        if proc.returncode == 0 or not isinstance(proc.returncode, int):
            return True
        logger.warning(
            "macOS open %r exited with code %s (%s).",
            args,
            proc.returncode,
            stderr.decode(errors="replace").strip() if isinstance(stderr, bytes) else str(stderr),
        )
        return False
    except subprocess.TimeoutExpired:
        logger.warning("macOS open timed out for %r; assuming launch in progress.", args)
        return True


def _open_terminal_macos_sandbox_clipboard(
    command: str,
    work_dir: str,
    terminal_app: str,
) -> bool:
    """Copy command to clipboard and open terminal at work_dir (App Sandbox safe)."""
    if not _copy_text_to_clipboard(command):
        logger.error("Aborting sandboxed terminal launch because clipboard copy failed.")
        return False

    app = terminal_app.strip() or "Terminal"
    target_dir = work_dir.strip() if work_dir else ""
    if not target_dir or not os.path.isdir(target_dir):
        fallback_home = real_home()
        target_dir = fallback_home if fallback_home and os.path.isdir(fallback_home) else ""

    open_args = ["/usr/bin/open", "-a", app]
    if target_dir:
        open_args.append(target_dir)
    return _run_macos_open(open_args)


def open_terminal_and_run(
    command: str,
    work_dir: str = "",
    terminal_app: str = "",
    auto_execute: bool = True,
) -> bool:
    """Launch an external terminal window, change to work_dir, and execute command.

    The terminal remains open after command completion to allow user interaction.

    Args:
        command: The shell command string to execute.
        work_dir: The directory to cd into before executing command.
        terminal_app: Optional custom terminal app name or path.
        auto_execute: When False, the command is placed on the shell prompt
            line without being run; the user presses Return to execute it.

    Returns:
        bool: True if terminal launch was successfully initiated.
    """
    cmd = command.strip()
    if not cmd:
        return False

    cwd = work_dir.strip() if work_dir else ""

    if not auto_execute:
        try:
            return _open_terminal_prefilled(cmd, cwd, terminal_app)
        except Exception as e:
            logger.error("Failed to pre-fill terminal with command '%s': %s", cmd, e)
            return False

    try:
        if sys.platform == "darwin":
            return _open_terminal_macos(cmd, cwd, terminal_app)
        elif sys.platform == "win32":
            return _open_terminal_windows(cmd, cwd, terminal_app)
        else:
            return _open_terminal_linux(cmd, cwd, terminal_app)
    except Exception as e:
        logger.error("Failed to launch terminal with command '%s': %s", cmd, e)
        return False


def _open_terminal_prefilled(command: str, work_dir: str, terminal_app: str) -> bool:
    """Open a terminal at work_dir with command typed on the prompt, not executed."""
    app = terminal_app.strip()
    if uses_sandbox_terminal_clipboard():
        return _open_terminal_macos_sandbox_clipboard(command, work_dir, app)

    if sys.platform == "win32":
        # cmd.exe cannot pre-fill its input line: open it at work_dir only,
        # so nothing runs without the user typing it.
        logger.info("Pre-fill is not supported by cmd.exe; opening terminal at %s", work_dir)
        subprocess.Popen(
            [app or "cmd.exe", "/K"],
            cwd=work_dir or None,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
        return True

    hint = tr("Press Up Arrow, then Return, to run the command.")
    launcher = build_prefill_launcher(command, work_dir, hint)
    try:
        if sys.platform == "darwin":
            # /usr/bin/open needs no AppleEvents; verify exit status so failures clean up.
            if not _run_macos_open(["/usr/bin/open", "-a", app or "Terminal", launcher]):
                shutil.rmtree(os.path.dirname(launcher), ignore_errors=True)
                return False
        else:
            resolved = resolve_linux_terminal(app)
            if resolved is None or not _popen_linux_terminal(
                [resolved[0], *resolved[1], "bash", launcher], work_dir
            ):
                shutil.rmtree(os.path.dirname(launcher), ignore_errors=True)
                return False
    except OSError:
        shutil.rmtree(os.path.dirname(launcher), ignore_errors=True)
        raise
    return True


def _open_terminal_macos(command: str, work_dir: str, terminal_app: str) -> bool:
    """Open macOS terminal and run command.

    Primary method: AppleScript tell application "Terminal" / "iTerm".
    Fallback: temp-script approach via 'open -a Terminal <script>' which
    requires no Automation permission and is 100% reliable.
    """
    app = terminal_app.strip()

    # Under macOS App Sandbox, neither cross-process AppleEvents (osascript) nor
    # temp .sh scripts work: LaunchServices rejects .sh with kLSAppDoesNotClaimTypeErr
    # (-10820) and sandboxed files inherit com.apple.quarantine. Copy the command
    # to the clipboard and open the resolved directory directly instead.
    if is_sandboxed():
        return _open_terminal_macos_sandbox_clipboard(command, work_dir, app or "Terminal")

    script_to_run = f"cd {shlex.quote(work_dir)} && {command}" if work_dir else command
    app_lower = app.lower() if app else ""
    is_iterm = bool(app and ("iterm" in app_lower))
    is_terminal = (not app) or ("terminal" in app_lower)

    # Custom terminal apps (e.g. Ghostty, Alacritty, kitty, WezTerm) on macOS:
    # They don't support Terminal.app's AppleScript dictionary; route directly to temp-script
    if app and not is_iterm and not is_terminal:
        return _open_terminal_macos_tempscript(command, work_dir, app)

    if is_iterm:
        applescript = [
            "/usr/bin/osascript",
            "-e", "on run argv",
            "-e", 'tell application "iTerm"',
            "-e", "activate",
            "-e", "tell current window",
            "-e", "create tab with default profile",
            "-e", "tell current session",
            "-e", "write text (item 1 of argv)",
            "-e", "end tell",
            "-e", "end tell",
            "-e", "end tell",
            "-e", "end run",
            "--",
            script_to_run,
        ]
        try:
            proc = subprocess.Popen(applescript, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                res = proc.communicate(timeout=3) if hasattr(proc, "communicate") else None
                stderr = res[1] if isinstance(res, (tuple, list)) and len(res) > 1 else b""
                if proc.returncode == 0 or not isinstance(proc.returncode, int):
                    return True
                logger.warning(
                    "iTerm AppleScript exited with code %s (%s), falling back to temp-script.",
                    proc.returncode,
                    stderr.decode(errors="replace").strip() if isinstance(stderr, bytes) else str(stderr),
                )
            except subprocess.TimeoutExpired:
                # The AppleEvent may still be delivered: never open a second terminal.
                logger.warning("iTerm AppleScript is still running; not starting a fallback terminal.")
                return True
        except Exception as e:
            logger.warning("iTerm AppleScript failed (%s), falling back to temp-script method.", e)
        return _open_terminal_macos_tempscript(command, work_dir, app or "iTerm")

    # Terminal.app — primary attempt via AppleScript.
    # A cold-started Terminal opens its default window by itself, so a bare
    # `do script` would add a second shell: reuse that startup window instead.
    applescript = [
        "/usr/bin/osascript",
        "-e", "on run argv",
        "-e", 'set wasRunning to application "Terminal" is running',
        "-e", 'tell application "Terminal"',
        "-e", "activate",
        "-e", "if wasRunning then",
        "-e", "do script (item 1 of argv)",
        "-e", "else",
        "-e", "repeat 50 times",
        "-e", "if (count of windows) > 0 then exit repeat",
        "-e", "delay 0.1",
        "-e", "end repeat",
        "-e", "if (count of windows) > 0 then",
        "-e", "do script (item 1 of argv) in window 1",
        "-e", "else",
        "-e", "do script (item 1 of argv)",
        "-e", "end if",
        "-e", "end if",
        "-e", "end tell",
        "-e", "end run",
        "--",
        script_to_run,
    ]
    try:
        proc = subprocess.Popen(applescript, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            res = proc.communicate(timeout=3) if hasattr(proc, "communicate") else None
            stderr = res[1] if isinstance(res, (tuple, list)) and len(res) > 1 else b""
            if proc.returncode == 0 or not isinstance(proc.returncode, int):
                return True
            logger.warning(
                "Terminal.app AppleScript exited with code %s (%s), falling back to temp-script.",
                proc.returncode,
                stderr.decode(errors="replace").strip() if isinstance(stderr, bytes) else str(stderr),
            )
        except subprocess.TimeoutExpired:
            # Still waiting (e.g. on the Automation permission prompt): the
            # AppleEvent may yet be delivered, so a fallback would open a second
            # terminal. Leave osascript running and report success.
            logger.warning("Terminal.app AppleScript is still running; not starting a fallback terminal.")
            return True
    except Exception as e:
        logger.warning(
            "Terminal.app AppleScript failed (%s), falling back to temp-script method.", e
        )

    # Fallback: write a temp shell script and open it with Terminal.app
    # This avoids Automation permission dialogs entirely.
    return _open_terminal_macos_tempscript(command, work_dir, app or "Terminal")


def _open_terminal_macos_tempscript(command: str, work_dir: str, app_name: str) -> bool:
    """Launch terminal by writing a self-deleting temp script and opening it.

    This method never requires macOS Automation permission, making it a safe
    fallback when the AppleScript approach is denied.
    """
    script_path = ""
    try:
        fd, script_path = tempfile.mkstemp(prefix="atbcmder-", suffix=".sh")
        lines = [
            "#!/usr/bin/env bash",
            # Remove the temp script on exit (INT / TERM / normal exit)
            f"trap 'rm -f {shlex.quote(script_path)}' EXIT INT TERM",
            "clear",
        ]
        if work_dir:
            lines.append(f"cd {shlex.quote(work_dir)}")
        lines.append(command)
        # Stay open after the command finishes for interactive use
        lines.append('exec "${SHELL:-/bin/bash}"')

        script_content = "\n".join(lines) + "\n"
        os.write(fd, script_content.encode())
        os.close(fd)
        os.chmod(script_path, 0o700)

        # open -a Terminal <script> works without Automation permission
        if not _run_macos_open(["/usr/bin/open", "-a", app_name, script_path]):
            try:
                os.unlink(script_path)
            except OSError:
                pass
            return False
        return True
    except Exception as e:
        if script_path:
            try:
                os.unlink(script_path)
            except OSError:
                pass
        logger.error("Temp-script terminal fallback failed: %s", e)
        return False


def _open_terminal_windows(command: str, work_dir: str, terminal_app: str) -> bool:
    """Open Windows Command Prompt / Terminal and run command."""
    term = terminal_app.strip() or "cmd.exe"
    if work_dir:
        full_cmd = f'cd /d "{work_dir}" && {command}'
    else:
        full_cmd = command

    args = [term, "/K", full_cmd]
    subprocess.Popen(
        args,
        cwd=work_dir or None,
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )
    return True


# Linux terminal emulators, probed in this order after the configured terminal and
# $TERMINAL. Each maps to the arguments that make it run a command (the command's
# argv follows): "--" for the GNOME family, "-x" where "-e" takes a single string.
LINUX_TERMINALS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("x-terminal-emulator", ("-e",)),
    ("ptyxis", ("--",)),
    ("kgx", ("--",)),
    ("gnome-terminal", ("--",)),
    ("konsole", ("-e",)),
    ("xfce4-terminal", ("-x",)),
    ("kitty", ()),
    ("alacritty", ("-e",)),
    ("wezterm", ("start", "--")),
    ("foot", ()),
    ("tilix", ("-x",)),
    ("mate-terminal", ("-x",)),
    ("xterm", ("-e",)),
)
_LINUX_EXEC_ARGS = dict(LINUX_TERMINALS)


def resolve_linux_terminal(
    terminal_app: str = "",
    *,
    which: Callable[[str], str | None] | None = None,
) -> tuple[str, tuple[str, ...]] | None:
    """Return ``(terminal, exec_args)`` for the first usable Linux terminal emulator.

    A terminal set in the options is used as configured even when it is not on
    ``PATH`` (it may be an absolute path or a wrapper); otherwise ``$TERMINAL`` and
    the known emulators are probed in order. Returns ``None`` when none is installed.
    """
    which = which or shutil.which
    configured = terminal_app.strip()
    if configured:
        # Known terminals use their required exec flags (e.g. "--" for GNOME,
        # "-x" for xfce4/tilix, () for kitty/foot); unknown wrappers default to "-e".
        name = os.path.basename(configured)
        return configured, _LINUX_EXEC_ARGS.get(name, ("-e",))
    env_term = os.environ.get("TERMINAL", "").strip()
    candidates = ([env_term] if env_term else []) + [name for name, _ in LINUX_TERMINALS]
    for name in candidates:
        if which(name):
            return name, _LINUX_EXEC_ARGS.get(os.path.basename(name), ("-e",))
    return None


def _popen_linux_terminal(argv: list[str], work_dir: str) -> bool:
    try:
        subprocess.Popen(argv, cwd=work_dir or None, start_new_session=True)
    except OSError as exc:
        logger.warning("Could not start terminal %s: %s", argv[0], exc)
        return False
    return True


def open_linux_terminal(work_dir: str = "", terminal_app: str = "") -> bool:
    """Open a Linux terminal window in *work_dir*. Return ``False`` when none could start."""
    resolved = resolve_linux_terminal(terminal_app)
    if resolved is None:
        logger.warning("No terminal emulator found on this system.")
        return False
    return _popen_linux_terminal([resolved[0]], work_dir)


def _open_terminal_linux(command: str, work_dir: str, terminal_app: str) -> bool:
    """Open a Linux terminal emulator and run *command*, keeping the shell open after it."""
    resolved = resolve_linux_terminal(terminal_app)
    if resolved is None:
        logger.warning("No terminal emulator found to run: %s", command)
        return False
    term, exec_args = resolved
    shell_cmd = (
        f'cd {shlex.quote(work_dir)} && {command}; exec "${{SHELL:-/bin/bash}}"'
        if work_dir
        else f'{command}; exec "${{SHELL:-/bin/bash}}"'
    )
    return _popen_linux_terminal([term, *exec_args, "bash", "-c", shell_cmd], work_dir)
