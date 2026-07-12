"""
Lua scripting engine wrapper around lupa.

If lupa is not installed, ``is_available()`` returns ``False`` and
``execute()`` raises ``ImportError``.
"""

from __future__ import annotations

import time
import threading
from typing import Any, Optional

from atbcmder.scripting.dc_api import DCApi
from atbcmder.scripting.sandbox import create_sandbox


class LuaEngine:
    """Wrapper around the lupa Lua runtime."""

    DEFAULT_TIMEOUT: float = 30.0  # seconds

    def __init__(self, dc_api: Optional[DCApi] = None) -> None:
        self._dc_api = dc_api or DCApi()
        self._runtime = None       # lupa.LuaRuntime (lazy)
        self._timeout_event: Optional[threading.Event] = None
        self._timer: Optional[threading.Timer] = None

    # --- availability --------------------------------------------------------

    @staticmethod
    def is_available() -> bool:
        """Check if lupa is installed."""
        try:
            import lupa  # type: ignore[import-untyped]  # noqa: F401
            return True
        except ImportError:
            return False

    # --- runtime ---

    def _get_runtime(self) -> Any:
        """Lazily create the Lua runtime."""
        if self._runtime is not None:
            return self._runtime

        try:
            from lupa import LuaRuntime  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "lupa is required for Lua scripting. Install with: pip install lupa"
            ) from exc

        self._runtime = LuaRuntime(unpack_returned_tuples=True)

        # Inject DC API
        dc_table = self._runtime.table_from(
            {
                "GetCurrentPath": self._dc_api.get_current_path,
                "GetSelectedFiles": self._dc_api.get_selected_files,
                "CopyFiles": self._dc_api.copy_files,
                "MoveFiles": self._dc_api.move_files,
                "DeleteFiles": self._dc_api.delete_files,
                "RenameFile": self._dc_api.rename_file,
                "RunCommand": self._dc_api.run_command,
                "ShowMessage": self._dc_api.show_message,
                "SetPanel": self._dc_api.set_panel,
                "Refresh": self._dc_api.refresh,
                "FileExists": self._dc_api.file_exists,
                "DirectoryExists": self._dc_api.directory_exists,
                "ExecuteOnTerminal": self._dc_api.execute_on_terminal,
            }
        )
        self._runtime.globals().DC = dc_table

        # Apply sandbox restrictions
        create_sandbox(self._runtime)

        return self._runtime

    # --- execution -----------------------------------------------------------

    def execute(self, script_source: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
        """Execute a Lua script string. Returns the result of the last expression."""
        runtime = self._get_runtime()

        # Set up timeout
        if timeout > 0:
            self._timeout_event = threading.Event()
            self._timer = threading.Timer(timeout, self._timeout_event.set)
            self._timer.daemon = True
            self._timer.start()

        try:
            result = runtime.execute(script_source)
            return result
        finally:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            self._timeout_event = None

    def execute_file(self, filepath: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
        """Execute a Lua script file."""
        with open(filepath, "r", encoding="utf-8") as f:
            source = f.read()
        return self.execute(source, timeout=timeout)

    def call_function(self, func_name: str, *args: Any, timeout: float = DEFAULT_TIMEOUT) -> Any:
        """Call a named Lua function with args."""
        runtime = self._get_runtime()
        func = runtime.globals().get(func_name)
        if func is None:
            raise ValueError(f"Lua function '{func_name}' not found")
        return func(*args)

    # --- cleanup ---

    def close(self) -> None:
        """Release the Lua runtime."""
        self._runtime = None