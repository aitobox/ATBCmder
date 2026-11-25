"""
Embedded command line — parse and dispatch typed commands.

Supports:
- ``cd <path>`` — navigate active panel
- ``cm_<command>`` — internal DC command
- ``<path>`` — navigate (if path exists)
- ``<program> [args]`` — run external program

History is persisted in the app config.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from typing import Callable, Optional

from atbcmder.utils.path_utils import expand_path

from atbcmder.core.cmd_registry import get_registry
from atbcmder.core.i18n import safe_tr, tr


# ---------------------------------------------------------------------------
# Command action types
# ---------------------------------------------------------------------------

@dataclass
class CommandResult:
    """Result of executing a command line input."""
    success: bool
    message: str = ""
    output_lines: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class CommandParser:
    """Parse typed command strings into executable actions."""

    def __init__(self, navigate_callback: Optional[Callable[[str], bool]] = None,
                 run_external_callback: Optional[Callable[[list[str]], int]] = None,
                 base_dir_provider: Optional[Callable[[], str]] = None) -> None:
        self._navigate = navigate_callback
        self._run_external = run_external_callback
        # Returns the active panel's directory; relative ``cd`` targets resolve against it.
        self._base_dir_provider = base_dir_provider

    def parse_and_execute(self, text: str) -> CommandResult:
        """Parse *text* and execute the action.

        Returns a :class:`CommandResult`.
        """
        text = text.strip()
        if not text:
            return CommandResult(success=True)

        # cd [path]
        if text == "cd" or text.startswith("cd ") or text.startswith("cd\t"):
            raw_target = text[2:].strip()
            path = _strip_wrapping_quotes(raw_target) if raw_target else "~"
            return self._do_navigate(path, expand=True)

        # cm_<command>
        if text.startswith("cm_"):
            return self._do_internal_command(text)

        # Looks like a path → navigate
        unquoted = _strip_wrapping_quotes(text)
        if _looks_like_path(unquoted):
            return self._do_navigate(unquoted, expand=True)

        # Otherwise → external command
        return self._do_external(text)

    def _do_navigate(self, path: str, expand: bool = True) -> CommandResult:
        """Navigate to *path*."""
        if expand:
            path = _expand_path(path)

        if self._base_dir_provider and not os.path.isabs(path):
            base = self._base_dir_provider()
            if base:
                path = os.path.normpath(os.path.join(base, path))

        if not os.path.isdir(path):
            return CommandResult(success=False, message=safe_tr("Directory not found: %s", path))

        if self._navigate:
            success = self._navigate(path)
            return CommandResult(
                success=success,
                message="" if success else safe_tr("Navigation failed: %s", path),
            )
        return CommandResult(success=False, message=tr("No navigation handler configured"))

    def _do_internal_command(self, cmd_name: str) -> CommandResult:
        """Execute an internal cm_* command."""
        reg = get_registry()
        if not reg.is_registered(cmd_name):
            return CommandResult(success=False, message=safe_tr("Unknown command: %s", cmd_name))

        try:
            reg.execute(cmd_name)
            return CommandResult(success=True, message=safe_tr("Executed: %s", cmd_name))
        except Exception as e:
            return CommandResult(success=False, message=str(e))

    def _do_external(self, text: str) -> CommandResult:
        """Execute an external command."""
        try:
            parts = shlex.split(text)
        except ValueError as e:
            return CommandResult(success=False, message=safe_tr("Parse error: %s", str(e)))

        if not parts:
            return CommandResult(success=True)

        cwd: Optional[str] = None
        if self._base_dir_provider:
            base = self._base_dir_provider()
            if base and os.path.isdir(base):
                cwd = base

        output_lines: list[str] = []
        try:
            if self._run_external:
                exit_code = self._run_external(parts)
            else:
                import subprocess
                result = subprocess.run(parts, capture_output=True, text=True, timeout=30, cwd=cwd)
                exit_code = result.returncode
                if result.stdout:
                    output_lines.extend(result.stdout.splitlines())
                if result.stderr:
                    output_lines.extend(result.stderr.splitlines())

            return CommandResult(
                success=(exit_code == 0),
                message=safe_tr("Exit code: %d", exit_code),
                output_lines=output_lines,
            )
        except FileNotFoundError:
            return CommandResult(success=False, message=tr("Command not found"))
        except Exception as e:
            return CommandResult(success=False, message=str(e))


def _looks_like_path(text: str) -> bool:
    """Heuristic: does *text* look like a path?"""
    return (text.startswith("/") or
            text.startswith("~") or
            text.startswith("./") or
            text.startswith("../") or
            (len(text) >= 2 and text[1] == ":" and text[0].isalpha()))  # Windows


def _strip_wrapping_quotes(path: str) -> str:
    """Remove one pair of matching surrounding quotes (``"a b"`` / ``'a b'``)."""
    if len(path) >= 2 and path[0] == path[-1] and path[0] in ("'", '"'):
        return path[1:-1]
    return path


def _expand_path(path: str) -> str:
    """Expand ~, $VAR, and %VAR% variables in *path* (delegates to shared utility)."""
    return expand_path(path)


# ---------------------------------------------------------------------------
# Command line history
# ---------------------------------------------------------------------------

class CommandHistory:
    """Manages command line history (up/down arrows)."""

    def __init__(self, max_size: int = 200) -> None:
        from collections import deque
        self._items: deque[str] = deque(maxlen=max_size)
        self._max_size = max_size
        self._cursor: int = -1       # current position for up/down navigation

    def add(self, command: str) -> None:
        """Add a command to history."""
        command = command.strip()
        if not command:
            return
        if self._items and self._items[-1] == command:
            return  # don't duplicate consecutive entries
        # deque(maxlen) automatically drops the oldest entry when full — O(1).
        self._items.append(command)
        self._cursor = len(self._items)

    def up(self) -> Optional[str]:
        """Get previous command (up arrow)."""
        if self._cursor > 0:
            self._cursor -= 1
            return self._items[self._cursor]
        return None

    def down(self) -> Optional[str]:
        """Get next command (down arrow)."""
        if self._cursor + 1 < len(self._items):
            self._cursor += 1
            return self._items[self._cursor]
        return None

    def reset_cursor(self) -> None:
        """Reset cursor to end of history."""
        self._cursor = len(self._items)

    def get_all(self) -> list[str]:
        """Return all history items."""
        return list(self._items)

    def clear(self) -> None:
        """Clear all history."""
        self._items.clear()
        self._cursor = -1

    def save(self) -> None:
        """Save to config (persistence)."""
        from atbcmder.core.config import Config
        Config().set("command_line", "history", list(self._items))

    def load(self) -> None:
        """Load from config."""
        from atbcmder.core.config import Config
        raw = Config().get("command_line", "history", default=[])
        if isinstance(raw, list):
            from collections import deque
            self._items = deque(
                (str(x) for x in raw[-self._max_size:]),
                maxlen=self._max_size,
            )
        self._cursor = len(self._items)