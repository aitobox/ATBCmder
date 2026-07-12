"""
Sandbox restrictions for Lua scripts.

Removes dangerous global functions to prevent scripts from executing
arbitrary system commands or accessing the filesystem outside DC.
"""

from __future__ import annotations

from typing import Any


# Functions to remove from Lua globals
DANGEROUS_GLOBALS = [
    "os",         # os.execute, os.exit, os.remove, os.rename
    "io",         # io.open, io.popen
    "loadfile",   # load external Lua files
    "dofile",     # same
    "require",    # load Lua modules
    "package",    # module system
]


def create_sandbox(runtime: Any) -> None:
    """Remove dangerous globals from the Lua runtime."""
    globals_table = runtime.globals()
    for name in DANGEROUS_GLOBALS:
        try:
            del globals_table[name]
        except Exception:
            pass