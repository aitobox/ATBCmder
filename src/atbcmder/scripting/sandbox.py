"""
Sandbox restrictions for Lua scripts.

Removes dangerous globals so scripts cannot execute arbitrary system commands,
load unchecked code, reach back into Python, or tamper with the timeout hook.
"""

from __future__ import annotations

from typing import Any


# Globals removed from the Lua environment.
DANGEROUS_GLOBALS = [
    "os",              # os.execute, os.exit, os.remove, os.rename
    "io",              # io.open, io.popen
    "load",            # compile arbitrary chunks (incl. binary bytecode)
    "loadstring",      # Lua 5.1 / LuaJIT alias of load
    "loadfile",        # load external Lua files
    "dofile",          # same
    "require",         # load Lua/C modules
    "package",         # module system (package.loadlib)
    "debug",           # debug.sethook would disable the timeout hook
    "python",          # lupa's bridge back into Python
    "collectgarbage",  # can stop the GC and exhaust memory
]


def create_sandbox(runtime: Any) -> None:
    """Remove dangerous globals from the Lua runtime."""
    globals_table = runtime.globals()
    for name in DANGEROUS_GLOBALS:
        globals_table[name] = None
