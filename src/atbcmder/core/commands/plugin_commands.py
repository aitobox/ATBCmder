"""
Plugin / packer commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_ConfigPlugins", "Plugins configuration", [], "Main", ""),
    ("cm_AddPlugin", "Add Plugin", [], "Main", ""),
    ("cm_PackerConfig", "Packer configuration", [], "Main", ""),
    ("cm_WcxConfig", "WCX plugin config", [], "Main", ""),
    ("cm_FileAssociation", "File association", [], "Main", ""),
    ("cm_RunScript", "Run Lua script", [], "Main", ""),
    ("cm_ScriptManager", "Script manager", [], "Main", ""),
    ("cm_EditScript", "Edit script", [], "Main", ""),
    ("cm_ExecuteScript", "Run Lua script", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Plugins", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)