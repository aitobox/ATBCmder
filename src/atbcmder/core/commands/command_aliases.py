"""
Command aliases and won't-port decisions for the former stub commands (Epic #318).

Only 21 of the 238 stub IDs were real Double Commander commands. The rest were
placeholder names with no DC behaviour to port. Each one now has one of three outcomes:

* an alias in :data:`COMMAND_ALIASES` (or :data:`OPTIONS_PAGE_ALIASES`) that runs an
  existing implemented command,
* an implementation (a ``cmd_*`` method on ``MainWindow``), or
* "won't port": the ID is listed in :data:`WONT_PORT` with the reason and is no longer
  registered.

``docs/tasks/31_stub_command_triage.md`` lists every decision.
"""

from __future__ import annotations

# alias command -> implemented target command. MainWindow binds each alias to the
# target's handler once all handlers are bound.
COMMAND_ALIASES: dict[str, str] = {
    # File
    "cm_ApplyFileAttr": "cm_SetFileProperties",
    "cm_ChangeFileAttr": "cm_SetFileProperties",
    "cm_SetAllFileProperties": "cm_SetFileProperties",
    "cm_CompareFileEntries": "cm_CompareContents",
    "cm_ShowDifferences": "cm_CompareContents",
    "cm_CopyDetails": "cm_CopyFileDetailsToClip",
    "cm_EditPlainText": "cm_Edit",
    "cm_FileInfo": "cm_FileProperties",
    "cm_ViewFileDetails": "cm_FileProperties",
    "cm_ShowFolderInfo": "cm_FileProperties",
    "cm_GroupRename": "cm_MultiRename",
    "cm_InternalViewer": "cm_View",
    "cm_RenameNoDialog": "cm_RenameOnly",
    "cm_ShowMoveDialog": "cm_Move",
    "cm_SplitToFiles": "cm_FileSpliter",
    "cm_CopyNoConfirm": "cm_CopyNoAsk",
    "cm_SetFileDate": "cm_SetFileProperties",
    "cm_MarkCopyNames": "cm_CopyNamesToClip",
    "cm_RenameNoAsk": "cm_MoveNoConfirm",
    # Panel / navigation
    "cm_ChangePanelRoot": "cm_ChangeDirToRoot",
    "cm_EjectDisk": "cm_Eject",
    "cm_CmdLineInPath": "cm_AddPathToCmdLine",
    "cm_GotoNextFile": "cm_GoToNextEntry",
    "cm_GotoPrevFile": "cm_GoToPrevEntry",
    "cm_History_next": "cm_ViewHistoryNext",
    "cm_History_prev": "cm_ViewHistoryPrev",
    "cm_RefreshNoClear": "cm_Refresh",
    "cm_SetBookmarks": "cm_AddDirToHotlist",
    "cm_SetHomeDir": "cm_ChangeDirToHome",
    "cm_SetPath": "cm_EditPath",
    "cm_SetPathFromHistory": "cm_DirHistory",
    "cm_SetPathFromPanel": "cm_TargetEqualSource",
    "cm_ShowFilter": "cm_QuickFilter",
    "cm_OpenDrive": "cm_SrcOpenDrives",
    "cm_OpenPathFromHistory": "cm_DirHistory",
    "cm_SetCurDir": "cm_EditPath",
    "cm_SyncSlaveDir": "cm_TargetEqualSource",
    # Mark
    "cm_MarkExtension_check": "cm_MarkCurrentExtension",
    "cm_MarkExtension_uncheck": "cm_UnmarkCurrentExtension",
    "cm_MarkMarkGroup": "cm_MarkPlus",
    "cm_SetMarkSelection": "cm_MarkPlus",
    "cm_SelectSave": "cm_SaveSelection",
    "cm_UndoSelection": "cm_RestoreSelection",
    # View
    "cm_FileNameColor": "cm_OptionsColors",
    "cm_ListView": "cm_BriefView",
    "cm_ShortcutBar": "cm_VisKeyButtons",
    "cm_ShowCustomFieldsDialog": "cm_OptionsColumns",
    "cm_UI_SetFont": "cm_OptionsFonts",
    "cm_ZoomIn": "cm_MainFontZoomIn",
    "cm_ZoomOut": "cm_MainFontZoomOut",
    # Window / tabs
    "cm_EnableMaximizeWindow": "cm_MaximizeWindow",
    "cm_EnableMinimizeWindow": "cm_MinimizeWindow",
    "cm_EnableRestoreWindow": "cm_RestoreWindow",
    "cm_RestoreTabs": "cm_LoadTabs",
    "cm_ShowNewTabDialog": "cm_NewTab",
    "cm_SetTabOptionDirsInNewTab": "cm_SetTabOptionLock",
    "cm_SetTabOptionPathLocked": "cm_SetTabOptionLockNoNavigation",
    "cm_SetTabOptionPathResets": "cm_SetTabOptionLockWithSubdirs",
    "cm_OpenTab": "cm_NewTab",
    "cm_LoadTab": "cm_LoadTabs",
    "cm_SaveTab": "cm_SaveTabs",
    "cm_ShowContextMenu": "cm_ContextMenu",
    # Operations / tools
    "cm_AllFileOperations": "cm_OperationsViewer",
    "cm_LogCmdLineParameters": "cm_DebugShowCommandParameters",
    "cm_SyncDirList": "cm_SyncDirs",
    "cm_FileLink": "cm_SymLink",
    "cm_OperationsLog": "cm_ViewLogFile",
    # Plugins
    "cm_PackerConfig": "cm_ConfigArchivers",
    "cm_WcxConfig": "cm_ConfigArchivers",
    # Network
    "cm_NetworkBrowser": "cm_ManageConnections",
    # Configuration
    "cm_Backup": "cm_ExportConfiguration",
    "cm_BackupRestore": "cm_ImportConfiguration",
    "cm_GUISettings": "cm_Options",
    "cm_SetLocale": "cm_OptionsLanguage",
    "cm_OptionsCheckForUpdate": "cm_CheckForUpdates",
}

# alias command -> Preferences page title (None opens the first page).
OPTIONS_PAGE_ALIASES: dict[str, str | None] = {
    "cm_LoggingSetup": "Log",
    "cm_OptionsFileHotlist": "Directory Hotlist",
    "cm_OptionsLeftPanel": "File Views",
    "cm_OptionsRightPanel": "File Views",
    "cm_OptionsPanel": "File Views",
    "cm_OptionsMisc": None,
    "cm_OptionsIcons": "General",
    "cm_OptionsLayout": "General",
    "cm_OptionsIgnoreList": "Ignore List",
}

_NOT_DC = "Not a Double Commander command and no defined behaviour to port."
_EDITOR = "Internal-editor command in DC (feditor.pas); the editor and the Edit menu handle it."
_PROGRESS = "Running operations are paused or cancelled from their progress dialog or the Operations viewer."
_FILTER = "Not a Double Commander command; the quick filter (cm_QuickFilter) covers filtering."
_HOTLIST_EDITOR = "Directory Hotlist editor action in DC, not a main-window command."
_DEV = "Developer-only placeholder with no user-facing behaviour."
_NO_PLUGIN_HOST = "Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins)."
_PLUGINS = (
    "ATBCmder has no plugin host (#352): DC's WCX/WDX/WFX/WLX plugins are native libraries for DC's "
    "plugin API, and archives, network file systems and viewers are built in. See docs/tasks/06."
)

# Former stub IDs that are no longer registered, with the reason.
WONT_PORT: dict[str, str] = {
    "cm_CancelCopy": _PROGRESS,
    "cm_CancelFileOperation": _PROGRESS,
    "cm_CopyProgressCancel": _PROGRESS,
    "cm_PauseCopy": _PROGRESS,
    "cm_StopCopy": _PROGRESS,
    "cm_CancelFileSearch": "Find Files has its own Cancel button.",
    "cm_ClientParameters": _NOT_DC,
    "cm_CopyByPanel_1": _NOT_DC,
    "cm_CopyByPanel_2": _NOT_DC,
    "cm_CopyRightPanel": "Not a Double Commander command; cm_Copy already copies to the opposite panel.",
    "cm_Debug": _DEV,
    "cm_Test": _DEV,
    "cm_ShowMessage": _DEV,
    "cm_ShowMouseMessage": _DEV,
    "cm_ShowString": _DEV,
    "cm_StringToFile": _DEV,
    "cm_Wave": _DEV,
    "cm_DeleteFullFilesList": _NOT_DC,
    "cm_DeleteSelectedFilesList": _NOT_DC,
    "cm_DirectoryHotlistExpandAll": _HOTLIST_EDITOR,
    "cm_DirectoryHotlistInsert": _HOTLIST_EDITOR,
    "cm_DirectoryHotlistRefresh": _HOTLIST_EDITOR,
    "cm_DirectoryHotlistSortBy": _HOTLIST_EDITOR,
    "cm_DiskOperation": _NOT_DC,
    "cm_DownloadFiles": "Not a Double Commander command; cm_Copy downloads from a network panel.",
    "cm_UploadFiles": "Not a Double Commander command; cm_Copy uploads to a network panel.",
    "cm_EditCopy": _EDITOR,
    "cm_EditCut": _EDITOR,
    "cm_EditPaste": _EDITOR,
    "cm_EditUndo": _EDITOR,
    "cm_EditRedo": _EDITOR,
    "cm_ExecuteDOSCommand": "DOS-specific; ATBCmder runs on macOS only.",
    "cm_ExpandAll": _NOT_DC,
    "cm_FilenameList": _NOT_DC,
    "cm_FilterByDate": _FILTER,
    "cm_FilterByExt": _FILTER,
    "cm_FilterByName": _FILTER,
    "cm_FilterByPattern": _FILTER,
    "cm_FilterClear": _FILTER,
    "cm_NoFilter": _FILTER,
    "cm_FindDupes": _NOT_DC,
    "cm_ICoConfig": _NOT_DC,
    "cm_Index": _NOT_DC,
    "cm_InsertFileEntry": _NOT_DC,
    "cm_Install": _NOT_DC,
    "cm_MatchInSelection": _NOT_DC,
    "cm_MatchPattern": _NOT_DC,
    "cm_MouseOptions": "Not a Double Commander command; the port has no separate mouse settings.",
    "cm_NextField": "Not a Double Commander command; Tab moves focus between fields.",
    "cm_PrevField": "Not a Double Commander command; Shift+Tab moves focus between fields.",
    "cm_NextSelected": _NOT_DC,
    "cm_NextView": _NOT_DC,
    "cm_PrevView": _NOT_DC,
    "cm_Numlock": "Mac keyboards have no Num Lock key.",
    "cm_OptionsDirectory_SortCheck": _NOT_DC,
    "cm_OptionsTree": "Not a Double Commander command; the port has no tree view settings page.",
    "cm_Printer": _NOT_DC,
    "cm_QuickFilter_checkAll": _NOT_DC,
    "cm_QuickFilter_uncheckAll": _NOT_DC,
    "cm_QuickSearch_checkAll": _NOT_DC,
    "cm_QuickSearch_uncheckAll": _NOT_DC,
    "cm_SaveCommandLine": _NOT_DC,
    "cm_SaveFilePosition": _NOT_DC,
    "cm_SearchInNext": _NOT_DC,
    "cm_SearchInPrev": _NOT_DC,
    "cm_SendByEmail": "Not a Double Commander command; macOS sharing is DC's cm_Share (tracked separately).",
    "cm_SetExportCommand": _NOT_DC,
    "cm_SetImportCommand": _NOT_DC,
    "cm_SetNewDir": _NOT_DC,
    "cm_SetRelativePath": _NOT_DC,
    "cm_ShowCheckBoxes": _NOT_DC,
    "cm_ShowExtendedByPattern": _NOT_DC,
    "cm_ShowExtendedView": _NOT_DC,
    "cm_ShowHorizontalTab": _NOT_DC,
    "cm_ShowVerticalTabs": _NOT_DC,
    "cm_ShowPanel": _NOT_DC,
    "cm_ShowPath": _NOT_DC,
    "cm_ShowProgressBar": _NOT_DC,
    "cm_SortBy": "Not a Double Commander command; use cm_SortByName, cm_SortByExt, cm_SortBySize, cm_SortByDate or cm_SortByAttr.",
    "cm_SortByByDefault": "Not a Double Commander command; use cm_SortByName, cm_SortByExt, cm_SortBySize, cm_SortByDate or cm_SortByAttr.",
    "cm_SyncWithExternal": _NOT_DC,
    "cm_Tag_Expand": _NOT_DC,
    "cm_ToolbarRestoreDefault": _NOT_DC,
    "cm_Translate": _NOT_DC,
    "cm_TreeList_refresh": _NOT_DC,
    "cm_UI_SetFont_defaults": _NOT_DC,
    "cm_ViewAllImages": _NOT_DC,
    # Configuration and View group (#321)
    "cm_OptionsMenu": "Not a Double Commander command; the port has no menu settings page.",
    "cm_OptionsTerminal": "Not a Double Commander command; the port has no terminal settings page.",
    "cm_ArchiveView": "Not a Double Commander command; opening a file as an archive is DC's cm_OpenArchive (#348).",
    "cm_ShowMenuBar": "Not a Double Commander command; the macOS menu bar cannot be hidden by an app.",
    "cm_TwoDrives": _NOT_DC,
    # Panel, Window, File, Mark, Sort and Operations group (#322)
    "cm_OpenTabBarrier": _NOT_DC,
    "cm_ApplyFileCommand": "Not a Double Commander command; type the command in the command line instead.",
    "cm_ExecuteShellCommand": "Not a Double Commander command; type the command in the command line instead.",
    "cm_MarkByAttr": "Not a Double Commander command; cm_MarkPlus selects by wildcard pattern.",
    "cm_MarkByContent": "Not a Double Commander command; Find Files searches by content.",
    "cm_MarkByDate": "Not a Double Commander command; cm_MarkPlus selects by wildcard pattern.",
    "cm_MarkBySize": "Not a Double Commander command; cm_MarkPlus selects by wildcard pattern.",
    "cm_SortByContent": _NOT_DC,
    "cm_SortNone": "Not a Double Commander command; panels are always sorted by a column.",
    "cm_RuntimeProperties": _NOT_DC,
    # Plugins group (#323)
    "cm_DsxConfig": _NO_PLUGIN_HOST,
    "cm_DsxOptions": _NO_PLUGIN_HOST,
    "cm_InstallDSX": _NO_PLUGIN_HOST,
    "cm_InstallDSXPlugin": _NO_PLUGIN_HOST,
    "cm_WdxConfig": _NO_PLUGIN_HOST,
    "cm_WfxConfig": _NO_PLUGIN_HOST,
    "cm_WlxConfig": _NO_PLUGIN_HOST,
    "cm_PluginsSetup": _NO_PLUGIN_HOST,
    "cm_OptionsPlugins": _NO_PLUGIN_HOST,
    # Plugin decision (#352)
    "cm_ConfigPlugins": _PLUGINS,
    "cm_AddPlugin": _PLUGINS,
    # Window and Tools group (#349)
    "cm_ExecuteToolbarItem": (
        "DC-internal command that clicks a toolbar button by its ID (DC stores it when a button gets "
        "a hotkey); ATBCmder toolbar buttons have no IDs, and their commands take hotkeys directly."
    ),
}
