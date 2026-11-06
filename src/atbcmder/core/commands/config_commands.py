"""
Configuration / options commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_Options", "Configuration / options", ['Cmd+,'], "Main", "configure"),
    ("cm_OptionsDirectoryHotlist", "Directory hotlist configuration", [], "Main", ""),
    ("cm_OptionsDirectoryHotlist_RemoveIrrelevant", "Remove irrelevant dir hotlist", [], "Main", ""),
    ("cm_QuickOptions", "Quick options", [], "Main", ""),
    ("cm_OptionsCheckForUpdate", "Check for updates dialog", [], "Main", ""),
    ("cm_OptionsHotKeys", "Hotkey configuration", [], "Main", ""),
    ("cm_OpenConfigDirectory", "Open Configuration Directory", [], "Main", ""),
    ("cm_OptionsToolbar", "Toolbar customization", [], "Main", ""),
    ("cm_OptionsColumns", "Custom columns configuration", [], "Main", ""),
    ("cm_OptionsFileAssociations", "File associations", [], "Main", ""),
    ("cm_OptionsLanguage", "Language selection", [], "Main", ""),
    ("cm_OptionsColors", "Colors configuration", [], "Main", ""),
    ("cm_OptionsIcons", "Icons configuration", [], "Main", ""),
    ("cm_OptionsFonts", "Fonts configuration", [], "Main", ""),
    ("cm_OptionsFileOperations", "File operations settings", [], "Main", ""),
    ("cm_OptionsFavorites", "Favorites configuration", [], "Main", ""),
    ("cm_OptionsPlugins", "Plugins configuration", [], "Main", ""),
    ("cm_OptionsViewer", "Viewer configuration", [], "Main", ""),
    ("cm_OptionsEditor", "Editor configuration", [], "Main", ""),
    ("cm_OptionsTerminal", "Terminal configuration", [], "Main", ""),
    ("cm_OptionsButtons", "Buttons bar configuration", [], "Main", ""),
    ("cm_OptionsLayout", "Layout configuration", [], "Main", ""),
    ("cm_OptionsMenu", "Show options menu", [], "Main", ""),
    ("cm_ExportConfiguration", "Export configuration to file", [], "Main", "document-export"),
    ("cm_ImportConfiguration", "Import configuration from file", [], "Main", "document-import"),
    ("cm_ConfigSaveSettings", "Save Settings", [], "Main", ""),
    ("cm_ConfigSavePos", "Save Position", [], "Main", ""),
    ("cm_ConfigArchivers", "Configuration of Archivers", [], "Main", ""),
    ("cm_ConfigFolderTabs", "Configuration of folder tabs", [], "Main", ""),
    ("cm_GrantFilesystemAccess", "Grant Filesystem Access", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Configuration", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)