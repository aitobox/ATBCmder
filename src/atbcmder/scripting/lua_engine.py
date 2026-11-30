"""
Lua scripting engine wrapper around lupa.

If lupa is not installed, ``is_available()`` returns ``False`` and
``execute()`` raises ``ImportError``.

Hardening (issue #207):

* The runtime is created without lupa's ``python.eval``/``python.builtins`` and with an
  attribute filter that denies all Python attribute access from Lua.
* Dangerous globals are removed by :func:`create_sandbox`.
* A count hook installed before ``debug`` is removed enforces the timeout and
  :meth:`LuaEngine.cancel`. ``pcall``/``xpcall``/``coroutine.resume``/``coroutine.close``
  re-raise the interrupt so scripts cannot swallow it, and ``coroutine.create``/``wrap``
  hook every new coroutine (Lua keeps one hook per coroutine).

Note: the default ``lupa`` module embeds PUC Lua 5.4+. LuaJIT does not call hooks from
JIT-compiled code, so the timeout is only reliable on PUC Lua.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional

from atbcmder.scripting.dc_api import DCApi
from atbcmder.scripting.sandbox import create_sandbox


# VM instructions between two interrupt checks.
HOOK_INSTRUCTION_COUNT = 1000

_INTERRUPT_MARKER = "__atbcmder_script_interrupted__"

# Installed while ``debug`` is still available; receives the Python check
# callable and the marker string. Protected-call functions are wrapped so an
# interrupt raised inside them propagates instead of being caught.
_GUARD_LUA = """
local check, marker, count = ...
local sethook, error = debug.sethook, error
local raw_pcall, raw_xpcall = pcall, xpcall
local co_create, co_resume, co_close = coroutine.create, coroutine.resume, coroutine.close

local function hook()
    if check() then error(marker, 0) end
end

local function reraise(...)
    if check() then error(marker, 0) end
    return ...
end

pcall = function(...) return reraise(raw_pcall(...)) end
xpcall = function(...) return reraise(raw_xpcall(...)) end
coroutine.resume = function(...) return reraise(co_resume(...)) end
if co_close then
    coroutine.close = function(...) return reraise(co_close(...)) end
end

-- debug.sethook stores the hook per coroutine, so every new coroutine must be
-- hooked explicitly or a loop inside it would never be interrupted.
coroutine.create = function(f)
    local co = co_create(f)
    sethook(co, hook, "", count)
    return co
end

local function unwrap(ok, ...)
    if not ok then error((...), 0) end
    return ...
end

coroutine.wrap = function(f)
    local co = coroutine.create(f)
    return function(...) return unwrap(reraise(co_resume(co, ...))) end
end

sethook(hook, "", count)
"""


class ScriptTimeoutError(TimeoutError):
    """The script exceeded its time limit."""


class ScriptCancelledError(RuntimeError):
    """The script was cancelled via :meth:`LuaEngine.cancel`."""


def _deny_attribute_access(obj: Any, attr_name: Any, is_setting: bool) -> Any:
    """lupa attribute filter: Lua may call exposed functions but never touch attributes."""
    raise AttributeError("access to Python attributes is not allowed from Lua scripts")


class LuaEngine:
    """Wrapper around the lupa Lua runtime."""

    DEFAULT_TIMEOUT: float = 30.0  # seconds

    def __init__(self, dc_api: Optional[DCApi] = None) -> None:
        self._dc_api = dc_api or DCApi()
        self._runtime = None       # lupa.LuaRuntime (lazy)
        self._deadline: Optional[float] = None
        self._cancel_event = threading.Event()
        self._interrupt: Optional[str] = None   # "timeout" | "cancel"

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

        runtime = LuaRuntime(
            unpack_returned_tuples=True,
            register_eval=False,
            register_builtins=False,
            attribute_filter=_deny_attribute_access,
        )

        api = self._dc_api
        functions: dict[str, Callable[..., Any]] = {
            "GetCurrentPath": api.get_current_path,
            "GetSelectedFiles": api.get_selected_files,
            "CopyFiles": api.copy_files,
            "MoveFiles": api.move_files,
            "DeleteFiles": api.delete_files,
            "RenameFile": api.rename_file,
            "RunCommand": api.run_command,
            "ShowMessage": api.show_message,
            "SetPanel": api.set_panel,
            "Refresh": api.refresh,
            "FileExists": api.file_exists,
            "DirectoryExists": api.directory_exists,
            "ExecuteOnTerminal": api.execute_on_terminal,
        }
        runtime.globals().DC = runtime.table_from(
            {name: self._wrap_api(runtime, fn) for name, fn in functions.items()}
        )

        guard = runtime.execute("return function(...) " + _GUARD_LUA + " end")
        guard(self._check_interrupt, _INTERRUPT_MARKER, HOOK_INSTRUCTION_COUNT)

        create_sandbox(runtime)
        self._runtime = runtime
        return runtime

    @staticmethod
    def _wrap_api(runtime: Any, fn: Callable[..., Any]) -> Callable[..., Any]:
        """Convert list results into Lua tables (raw Python lists are not indexable)."""
        def call(*args: Any) -> Any:
            result = fn(*args)
            if isinstance(result, (list, tuple)):
                return runtime.table_from(list(result))
            return result
        return call

    # --- interruption --------------------------------------------------------

    def _check_interrupt(self) -> bool:
        """Called from the Lua count hook; True means abort the script."""
        if self._interrupt is not None:
            return True
        if self._cancel_event.is_set():
            self._interrupt = "cancel"
            return True
        if self._deadline is not None and time.monotonic() > self._deadline:
            self._interrupt = "timeout"
            return True
        return False

    def cancel(self) -> None:
        """Request the running script to stop (thread-safe)."""
        self._cancel_event.set()

    def _run(self, func: Callable[[], Any], timeout: float) -> Any:
        """Run *func* under the timeout/cancel guard, translating interrupts."""
        self._interrupt = None
        self._deadline = time.monotonic() + timeout if timeout > 0 else None
        try:
            return func()
        except Exception as exc:
            if self._interrupt == "timeout":
                raise ScriptTimeoutError(
                    f"Lua script timed out after {timeout:g} seconds"
                ) from exc
            if self._interrupt == "cancel":
                raise ScriptCancelledError("Lua script was cancelled") from exc
            raise
        finally:
            self._deadline = None
            self._interrupt = None
            self._cancel_event.clear()

    def set_args(self, args: list[str]) -> None:
        """Expose *args* to the script as the 1-based global table ``arg`` (DC's ExecuteScript)."""
        runtime = self._get_runtime()
        runtime.globals().arg = runtime.table_from(list(args))

    # --- execution -----------------------------------------------------------

    def execute(self, script_source: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
        """Execute a Lua script string. Returns the result of the last expression.

        Raises :class:`ScriptTimeoutError` after *timeout* seconds (``0`` disables the
        limit) and :class:`ScriptCancelledError` after :meth:`cancel`.
        """
        runtime = self._get_runtime()
        return self._run(lambda: runtime.execute(script_source), timeout)

    def execute_file(self, filepath: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
        """Execute a Lua script file."""
        with open(filepath, "r", encoding="utf-8") as f:
            source = f.read()
        return self.execute(source, timeout=timeout)

    def call_function(self, func_name: str, *args: Any, timeout: float = DEFAULT_TIMEOUT) -> Any:
        """Call a named Lua function with args."""
        runtime = self._get_runtime()
        func = runtime.globals()[func_name]
        if func is None:
            raise ValueError(f"Lua function '{func_name}' not found")
        return self._run(lambda: func(*args), timeout)

    # --- cleanup ---

    def close(self) -> None:
        """Release the Lua runtime."""
        self._runtime = None
