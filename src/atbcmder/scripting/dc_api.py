"""
ATBCmder API exposed to Lua scripts.

All methods are stubs that return sensible defaults. When wired into the
real application, these will delegate to the active panels, file ops,
and UI.

``RunCommand`` and ``ExecuteOnTerminal`` run arbitrary shell commands, so they
require an explicit ``confirm_command`` callback that returns ``True``; without
one (or if it raises) the command is refused and ``-1`` is returned.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


def _as_list(value: Any) -> list[Any]:
    """Convert a Python list/tuple/str or a lupa Lua table into a list of values.

    Iterating a Lua table directly yields its *keys* (1, 2, ...), not the values,
    which would hand integers to ``shutil``/``os`` calls.
    """
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, str):
        return [value]
    values = getattr(value, "values", None)
    if callable(values):
        return list(values())
    return list(value)


class DCApi:
    """DC API functions exposed to Lua scripts."""

    def __init__(self, confirm_command: Optional[Callable[[str], bool]] = None) -> None:
        self._confirm_command = confirm_command
        self._current_path: str = "/"
        self._selected_files: list[str] = []
        self._messages: list[str] = []    # captured messages for testing

    # --- panel ---

    def set_context(self, current_path: str, selected_files: list[str]) -> None:
        """Seed the panel state a script sees (called on the GUI thread before a run)."""
        self._current_path = current_path
        self._selected_files = list(selected_files)

    def get_current_path(self) -> str:
        """Return the path of the active panel."""
        return self._current_path

    def set_panel(self, dir_path: str) -> bool:
        """Set the active panel to *dir_path*."""
        import os
        self._current_path = dir_path
        return os.path.isdir(dir_path)

    def get_selected_files(self) -> list[str]:
        """Return the list of selected file paths."""
        return list(self._selected_files)

    def refresh(self) -> None:
        """Refresh the active panel."""
        pass

    # --- file operations ---

    def copy_files(self, sources: list[str], dest: str) -> bool:
        """Copy files to destination."""
        import shutil
        try:
            for src in _as_list(sources):
                shutil.copy2(src, dest)
            return True
        except Exception:
            return False

    def move_files(self, sources: list[str], dest: str) -> bool:
        """Move files to destination."""
        import shutil
        try:
            for src in _as_list(sources):
                shutil.move(src, dest)
            return True
        except Exception:
            return False

    def delete_files(self, paths: list[str]) -> bool:
        """Delete files."""
        import os
        try:
            for p in _as_list(paths):
                if os.path.islink(p) or not os.path.isdir(p):
                    os.unlink(p)
                else:
                    import shutil
                    shutil.rmtree(p)
            return True
        except Exception:
            return False

    def rename_file(self, old_path: str, new_path: str) -> bool:
        """Rename/move a file."""
        import os
        try:
            os.rename(old_path, new_path)
            return True
        except Exception:
            return False

    # --- query ---

    @staticmethod
    def file_exists(path: str) -> bool:
        import os
        return os.path.isfile(path)

    @staticmethod
    def directory_exists(path: str) -> bool:
        import os
        return os.path.isdir(path)

    # --- system ---

    def set_command_confirmer(self, confirm_command: Optional[Callable[[str], bool]]) -> None:
        """Install the callback that must approve RunCommand/ExecuteOnTerminal."""
        self._confirm_command = confirm_command

    def _command_allowed(self, command: str) -> bool:
        """Ask the confirmation callback; deny when absent or failing."""
        if self._confirm_command is None:
            logger.warning("Lua script command refused (no confirmation handler): %s", command)
            return False
        try:
            return bool(self._confirm_command(str(command)))
        except Exception:
            logger.exception("Command confirmation failed; refusing: %s", command)
            return False

    def run_command(self, command: str, timeout: float = 30.0) -> int:
        """Run an external command after user confirmation. Returns exit code, -1 if refused."""
        import subprocess
        if not self._command_allowed(command):
            return -1
        try:
            result = subprocess.run(command, shell=True, capture_output=True, timeout=timeout)
            return result.returncode
        except subprocess.TimeoutExpired:
            return -1
        except Exception:
            return -1

    def execute_on_terminal(self, command: str) -> int:
        """Execute a command in a new terminal window after user confirmation."""
        import subprocess, sys
        if not self._command_allowed(command):
            return -1
        if sys.platform == "darwin":
            try:
                from atbcmder.platform.terminal import open_terminal_and_run
                return 0 if open_terminal_and_run(command) else -1
            except Exception:
                return -1
        elif sys.platform == "win32":
            full = ["cmd", "/c", "start", "", "cmd", "/c", command]
        else:
            full = ["xterm", "-e", command]
        try:
            subprocess.Popen(full)
            return 0
        except Exception:
            return -1

    # --- UI ---

    def show_message(self, msg: str) -> None:
        """Show a message dialog."""
        self._messages.append(msg)

    @property
    def messages(self) -> list[str]:
        """Captured messages (for testing)."""
        return list(self._messages)