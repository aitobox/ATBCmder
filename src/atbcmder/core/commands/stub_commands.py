"""
Commands that have no category module of their own: aliases of implemented commands,
Double Commander commands still waiting for an implementation, and IDs bound by ``MainWindow``.

Each ID carries the category of its DC menu group. Former placeholder IDs that were dropped are
listed with the reason in :data:`atbcmder.core.commands.command_aliases.WONT_PORT`.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS: dict[str, str] = {
    # File
    "cm_ApplyFileAttr": "File",
    "cm_ChangeFileAttr": "File",
    "cm_CompareFileEntries": "File",
    "cm_CompareFiles": "File",
    "cm_CopyDetails": "File",
    "cm_CopyDialog": "File",
    "cm_CopyFullNamesToClip": "File",
    "cm_CopyNames": "File",
    "cm_CopyNetNamesToClip": "File",
    "cm_CopyToClipboard": "File",
    "cm_CutToClipboard": "File",
    "cm_EditNew": "File",
    "cm_EditPlainText": "File",
    "cm_ExtractFilesFromArchive": "File",
    "cm_FileAssoc": "File",
    "cm_FileInfo": "File",
    "cm_FileLink": "File",
    "cm_GroupRename": "File",
    "cm_HardLink": "File",
    "cm_InternalViewer": "File",
    "cm_OpenArchive": "File",
    "cm_PackFiles": "File",
    "cm_Properties": "File",
    "cm_QuickView": "File",
    "cm_RenameNoAsk": "File",
    "cm_RenameNoDialog": "File",
    "cm_SaveFileDetailsToFile": "File",
    "cm_SetAllFileProperties": "File",
    "cm_ShowCopyDialog": "File",
    "cm_ShowDifferences": "File",
    "cm_ShowFolderInfo": "File",
    "cm_ShowMoveDialog": "File",
    "cm_ShowRenameDialog": "File",
    "cm_SplitToFiles": "File",
    "cm_SymLink": "File",
    "cm_TransferLeft": "File",
    "cm_TransferRight": "File",
    "cm_ViewFileDetails": "File",
    # Panel
    "cm_ChangePanelRoot": "Panel",
    "cm_CmdLineInPath": "Panel",
    "cm_DirectoryHotlist": "Panel",
    "cm_DirectoryHotlistAdd": "Panel",
    "cm_Eject": "Panel",
    "cm_EjectDisk": "Panel",
    "cm_FocusTreeView": "Panel",
    "cm_GotoNextFile": "Panel",
    "cm_GotoPrevFile": "Panel",
    "cm_History_next": "Panel",
    "cm_History_prev": "Panel",
    "cm_RefreshNoClear": "Panel",
    "cm_SetBookmarks": "Panel",
    "cm_SetHomeDir": "Panel",
    "cm_SetPath": "Panel",
    "cm_SetPathFromHistory": "Panel",
    "cm_SetPathFromPanel": "Panel",
    "cm_ShowFilter": "Panel",
    "cm_SwitchIgnoreList": "Panel",
    "cm_SyncChangeDir": "Panel",
    # Mark
    "cm_LoadSelectionFromFile": "Mark",
    "cm_MarkCurrentPath": "Mark",
    "cm_MarkEverything": "Mark",
    "cm_MarkExtension_check": "Mark",
    "cm_MarkExtension_uncheck": "Mark",
    "cm_MarkMarkGroup": "Mark",
    "cm_RestoreSelection": "Mark",
    "cm_SaveSelection": "Mark",
    "cm_SaveSelectionToFile": "Mark",
    "cm_SelectAll": "Mark",
    "cm_SelectSave": "Mark",
    "cm_SetMarkSelection": "Mark",
    "cm_UndoSelection": "Mark",
    "cm_UnmarkAll": "Mark",
    "cm_UnmarkCurrentName": "Mark",
    "cm_UnmarkCurrentPath": "Mark",
    "cm_UnmarkEverything": "Mark",
    # Sort
    "cm_ReverseOrder": "Sort",
    "cm_SetSortMode": "Sort",
    "cm_UniversalSingleDirectSort": "Sort",
    # View
    "cm_ShortcutBar": "View",
    "cm_ShowCustomFieldsDialog": "View",
    "cm_ShowTabBar": "View",
    "cm_ShowTreePanel": "View",
    "cm_ToggleFullscreenConsole": "View",
    "cm_ToggleHidden": "View",
    "cm_ToggleShowHide": "View",
    "cm_ToolBar": "View",
    "cm_UI_SetFont": "View",
    "cm_ZoomIn": "View",
    "cm_ZoomOut": "View",
    "cm_ZoomReset": "View",
    # Window
    "cm_CloseWindow": "Window",
    "cm_ContextMenu": "Window",
    "cm_Duplicatetab": "Window",
    "cm_EnableMaximizeWindow": "Window",
    "cm_EnableMinimizeWindow": "Window",
    "cm_EnableRestoreWindow": "Window",
    "cm_ExitGracefully": "Window",
    "cm_LoadTabs": "Window",
    "cm_MaximizePanel": "Window",
    "cm_PrevTab": "Window",
    "cm_RestoreTabs": "Window",
    "cm_SaveTabs": "Window",
    "cm_ShowContextMenu": "Window",
    "cm_ShowNewTabDialog": "Window",
    "cm_TabsList": "Window",
    "cm_TabsPopup": "Window",
    # Operations
    "cm_AllFileOperations": "Operations",
    "cm_Benchmark": "Operations",
    "cm_ExecuteToolbarItem": "Operations",
    "cm_LogCmdLineParameters": "Operations",
    "cm_OperationsPanel": "Operations",
    "cm_ShowButtonMenu": "Operations",
    "cm_SyncDirList": "Operations",
    # Configuration
    "cm_Backup": "Configuration",
    "cm_BackupRestore": "Configuration",
    "cm_DirectoryHotlistConfigure": "Configuration",
    "cm_GUISettings": "Configuration",
    "cm_LoggingSetup": "Configuration",
    "cm_OperationsConfig": "Configuration",
    "cm_OptionsFileHotlist": "Configuration",
    "cm_OptionsIgnoreList": "Configuration",
    "cm_OptionsLeftPanel": "Configuration",
    "cm_OptionsMisc": "Configuration",
    "cm_OptionsPanel": "Configuration",
    "cm_OptionsPreview": "Configuration",
    "cm_OptionsRightPanel": "Configuration",
    "cm_OptionsTabs": "Configuration",
    "cm_OptionsView": "Configuration",
    "cm_SetLocale": "Configuration",
    "cm_ShowOptions": "Configuration",
    # Plugins
    "cm_ExecuteScript": "Plugins",
    "cm_InstallDSXPlugin": "Plugins",
}


# Double Commander commands whose ``cmd_*`` method on MainWindow is still a placeholder. They
# keep an empty description (the status bar spells out the ID) until they are implemented.
_PENDING_DC_COMMANDS: frozenset[str] = frozenset({
    "cm_ContextMenu", "cm_CopyNetNamesToClip", "cm_ExecuteScript", "cm_ExecuteToolbarItem", "cm_FocusTreeView",
    "cm_MarkCurrentPath", "cm_OpenArchive", "cm_RenameNoAsk", "cm_SaveFileDetailsToFile",
    "cm_SetSortMode", "cm_ShowButtonMenu", "cm_SwitchIgnoreList", "cm_SyncChangeDir",
    "cm_ToggleFullscreenConsole", "cm_TransferLeft", "cm_TransferRight",
    "cm_UniversalSingleDirectSort", "cm_UnmarkCurrentPath",
})


def register(reg: CommandRegistry) -> None:
    for cmd_id, category in _COMMANDS.items():
        if reg.is_registered(cmd_id):
            continue
        if cmd_id in _PENDING_DC_COMMANDS:
            description = ""
        else:
            description = cmd_id.replace("cm_", "").replace("_", " ")
        reg.register_stub(cmd_id, description=description, category=category)
