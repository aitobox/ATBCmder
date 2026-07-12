"""
Plugin / packer commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_PluginsSetup", "Plugins configuration", "", ""),
    ("cm_PackerConfig", "Packer configuration", "", ""),
    ("cm_WcxConfig", "WCX plugin config", "", ""),
    ("cm_WdxConfig", "WDX plugin config", "", ""),
    ("cm_WfxConfig", "WFX plugin config", "", ""),
    ("cm_WlxConfig", "WLX plugin config", "", ""),
    ("cm_DsxConfig", "DSX plugin config", "", ""),
    ("cm_InstallDSX", "Install DSX plugin", "", ""),
    ("cm_DsxOptions", "DSX plugin options", "", ""),
    ("cm_FileAssociation", "File association", "", ""),
    ("cm_RunScript", "Run Lua script", "", ""),
    ("cm_ScriptManager", "Script manager", "", ""),
    ("cm_EditScript", "Edit script", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Plugins", default_shortcut=shortcut, icon_name=icon)