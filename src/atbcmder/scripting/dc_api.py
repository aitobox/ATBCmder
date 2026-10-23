"""
ATBCmder API exposed to Lua scripts.

All methods are stubs that return sensible defaults. When wired into the
real application, these will delegate to the active panels, file ops,
and UI.
"""

from __future__ import annotations

from typing import Any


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

    def __init__(self) -> None:
        self._current_path: str = "/"
        self._selected_files: list[str] = []
        self._messages: list[str] = []    # captured messages for testing

    # --- panel ---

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
                if os.path.isdir(p):
                    import shutil
                    shutil.rmtree(p)
                else:
                    os.remove(p)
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

    @staticmethod
    def run_command(command: str) -> int:
        """Run an external command. Returns exit code."""
        import subprocess
        try:
            result = subprocess.run(command, shell=True, capture_output=True)
            return result.returncode
        except Exception:
            return -1

    @staticmethod
    def execute_on_terminal(command: str) -> int:
        """Execute a command in a new terminal window."""
        import subprocess, sys
        if sys.platform == "darwin":
            try:
                from atbcmder.platform.terminal import open_terminal_and_run
                return 0 if open_terminal_and_run(command) else -1
            except Exception:
                return -1
        elif sys.platform == "win32":
            full = ["cmd", "/c", "start", "cmd", "/c", command]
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