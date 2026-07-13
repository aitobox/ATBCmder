"""
Configuration / options commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_Options", "Configuration / options", "Alt+F3", "configure"),
    ("cm_OptionsDirectoryHotlist", "Directory hotlist configuration", "", ""),
    ("cm_OptionsDirectoryHotlist_RemoveIrrelevant", "Remove irrelevant dir hotlist", "", ""),
    ("cm_QuickOptions", "Quick options", "", ""),
    ("cm_OptionsCheckForUpdate", "Check for updates dialog", "", ""),
    ("cm_OptionsHotKeys", "Hotkey configuration", "", ""),
    ("cm_OptionsToolbar", "Toolbar customization", "", ""),
    ("cm_OptionsColumns", "Custom columns configuration", "", ""),
    ("cm_OptionsFileAssociations", "File associations", "", ""),
    ("cm_OptionsLanguage", "Language selection", "", ""),
    ("cm_OptionsColors", "Colors configuration", "", ""),
    ("cm_OptionsIcons", "Icons configuration", "", ""),
    ("cm_OptionsFonts", "Fonts configuration", "", ""),
    ("cm_OptionsFileOperations", "File operations settings", "", ""),
    ("cm_OptionsFavorites", "Favorites configuration", "", ""),
    ("cm_OptionsPlugins", "Plugins configuration", "", ""),
    ("cm_OptionsViewer", "Viewer configuration", "", ""),
    ("cm_OptionsEditor", "Editor configuration", "", ""),
    ("cm_OptionsTerminal", "Terminal configuration", "", ""),
    ("cm_OptionsButtons", "Buttons bar configuration", "", ""),
    ("cm_OptionsLayout", "Layout configuration", "", ""),
    ("cmOptionsMenu", "Show options menu", "", ""),
    ("cm_ExportConfiguration", "Export configuration to file", "", "document-export"),
    ("cm_ImportConfiguration", "Import configuration from file", "", "document-import"),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Configuration", default_shortcut=shortcut, icon_name=icon)