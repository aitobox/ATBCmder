"""
Lua scripting engine for Double Commander.

Uses ``lupa`` (Python binding to LuaJIT/Lua) as the runtime. If lupa is not
installed, the engine gracefully degrades — ``is_available()`` returns False.

The engine exposes a ``DC`` API table to Lua scripts with functions for file
operations, panel navigation, and UI interaction.
"""

from atbcmder.scripting.lua_engine import LuaEngine
from atbcmder.scripting.dc_api import DCApi
from atbcmder.scripting.script_manager import ScriptManager, ScriptInfo
from atbcmder.scripting.sandbox import create_sandbox

__all__ = [
    "LuaEngine",
    "DCApi",
    "ScriptManager",
    "ScriptInfo",
    "create_sandbox",
]