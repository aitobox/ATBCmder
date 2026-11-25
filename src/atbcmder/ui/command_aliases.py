"""
Legacy command-ID aliases resolved to existing ``MainWindow`` handlers.

Double Commander configs, keymaps and scripts use a number of older or
alternative ``cm_*`` names for commands that ATBCmder already implements under
their canonical name.  The registry keeps every legacy ID registered (so
imports never break); the tables here bind those IDs to the working handler so
they are reported as ``implemented`` instead of stubs (issue #251).
"""
from __future__ import annotations

# Legacy command ID -> name of the ``MainWindow`` method that implements it.
METHOD_ALIASES: dict[str, str] = {
    # Clipboard / file
    "cm_CopyFileNameToClip": "cmd_CopyNamesToClip",
    "cm_CopyNames": "cmd_CopyNamesToClip",
    "cm_CopyFullFilePathToClip": "cmd_CopyFullNamesToClip",
    "cm_CopyFullPath": "cmd_CopyFullNamesToClip",
    "cm_ShowCopyDialog": "cmd_Copy",
    "cm_CopyDialog": "cmd_Copy",
    "cm_ShowRenameDialog": "cmd_RenameOnly",
    "cm_ExtractFilesFromArchive": "cmd_ExtractFiles",
    # Navigation / panel / hotlist
    "cm_DirectoryHotlist": "cmd_DirHotList",
    "cm_DirectoryHotlistAdd": "cmd_AddDirToHotlist",
    "cm_GoToUp": "cmd_ChangeDirToParent",
    "cm_GoToPrev": "cmd_ViewHistoryPrev",
    "cm_GoToNext": "cmd_ViewHistoryNext",
    "cm_LeftOpen": "cmd_LeftOpenDrives",
    "cm_RightOpen": "cmd_RightOpenDrives",
    # View / toggle
    "cm_ToggleHidden": "_toggle_show_hidden",
    "cm_ToggleShowHide": "_toggle_show_hidden",
    "cm_ShowCommandLine": "cmd_VisSemanticCommand",
    "cm_ShowButtons": "cmd_VisButtonbar",
    "cm_ToolBar": "cmd_VisButtonbar",
    "cm_ShowDirTree": "cmd_TreeView",
    "cm_ShowTreePanel": "cmd_TreeView",
    "cm_ShowLog": "cmd_ViewLogFile",
    # Selection / mark
    "cm_SelectAll": "cmd_MarkMarkAll",
    "cm_MarkEverything": "cmd_MarkMarkAll",
    "cm_UnmarkAll": "cmd_MarkUnmarkAll",
    "cm_UnmarkEverything": "cmd_MarkUnmarkAll",
    "cm_MarkGroup": "cmd_MarkPlus",
    "cm_UnmarkGroup": "cmd_MarkMinus",
    "cm_UnmarkCurrentExt": "cmd_UnmarkCurrentExtension",
    # Options (whole dialog)
    "cm_ShowOptions": "cmd_Options",
    "cm_QuickOptions": "cmd_Options",
    # Help / app / window
    "cm_HelpAbout": "cmd_About",
    "cm_HelpKeyboard": "cmd_Keyboard",
    "cm_Changelog": "cmd_ReleaseNotes",
    "cm_VisitHomepage": "cmd_VisitHomePage",
    "cm_CloseWindow": "cmd_Exit",
    "cm_ExitGracefully": "cmd_Exit",
    "cm_Duplicatetab": "_duplicate_active_tab",
    "cm_SearchInFiles": "cmd_Search",
    "cm_ShowSysInfo": "cmd_SystemStatus",
    # Tabs / window helpers
    "cm_TabsList": "cmd_ShowTabsList",
    "cm_TabsPopup": "cmd_ShowTabsList",
    "cm_SortReverse": "cmd_ReverseOrder",
}

# Legacy command ID -> English ``page_title`` of the Preferences page to open.
# Titles must match ``OptionsDialog._pages`` (see ``OptionsDialog._switch_to_page``).
OPTIONS_PAGE_ALIASES: dict[str, str] = {
    "cm_OpenAssoc": "File Associations",
    "cm_DirectoryHotlistConfigure": "Directory Hotlist",
    "cm_OptionsDirectoryHotlist": "Directory Hotlist",
    "cm_OptionsHotKeys": "Hotkeys",
    "cm_OptionsLanguage": "Language",
    "cm_OptionsColumns": "File Views",
    "cm_OptionsView": "File Views",
    "cm_OptionsFonts": "General",
    "cm_OptionsColors": "General",
    "cm_OptionsEditor": "Editor",
    "cm_OptionsViewer": "Viewer",
    "cm_OptionsPreview": "Viewer",
    "cm_OptionsFavorites": "Favorite Tabs",
    "cm_OptionsTabs": "Folder Tabs",
    "cm_ShowTabOptions": "Folder Tabs",
    "cm_OptionsToolbar": "Toolbar",
    "cm_OptionsButtons": "Toolbar",
    "cm_OptionsFileOperations": "Operations",
    "cm_OperationsConfig": "Operations",
}
