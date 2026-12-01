# Task: Stub command triage (Epic #318)

## Overview

After `MainWindow` was built, the registry held 238 stub commands, 169 of them in a catch-all
Misc bucket. Only 21 of the 238 IDs are real Double Commander commands
(`procedure TMainCommands.cm_*` in `.doublecmd/src/umaincommands.pas`); the rest were
placeholder names. Every stub now has one outcome:

- **Alias**: runs an existing command. Listed in `COMMAND_ALIASES` and `OPTIONS_PAGE_ALIASES`
  (`src/atbcmder/core/commands/command_aliases.py`).
- **Implemented**: has its own `cmd_*` handler.
- **Follow-up**: a DC command (or a useful macOS command) that needed its own issue (#347–#352).
- **Won't port**: dropped from the registry. Listed with the reason in `WONT_PORT`.

`tests/panels/test_command_parity.py` and `tests/panels/test_pending_dc_commands.py` keep the code
and these decisions in step; the latter also checks that every `TMainCommands.cm_*` procedure is
registered and implemented, or listed in `WONT_PORT`.

## Status

✅ Done (#319–#325, follow-ups #347–#352).

## Aliases

| Command | Runs |
|---|---|
| `cm_AllFileOperations` | `cm_OperationsViewer` |
| `cm_ApplyFileAttr` | `cm_SetFileProperties` |
| `cm_Backup` | `cm_ExportConfiguration` |
| `cm_BackupRestore` | `cm_ImportConfiguration` |
| `cm_ChangeFileAttr` | `cm_SetFileProperties` |
| `cm_ChangePanelRoot` | `cm_ChangeDirToRoot` |
| `cm_CmdLineInPath` | `cm_AddPathToCmdLine` |
| `cm_CompareFileEntries` | `cm_CompareContents` |
| `cm_CopyDetails` | `cm_CopyFileDetailsToClip` |
| `cm_CopyNoConfirm` | `cm_CopyNoAsk` |
| `cm_EditPlainText` | `cm_Edit` |
| `cm_EjectDisk` | `cm_InternalViewer` | Shift+F3: opens the built-in viewer, skipping file associations, the external viewer and the audio player (#365). |
| `cm_Eject` |
| `cm_EnableMaximizeWindow` | `cm_MaximizeWindow` |
| `cm_EnableMinimizeWindow` | `cm_MinimizeWindow` |
| `cm_EnableRestoreWindow` | `cm_RestoreWindow` |
| `cm_FileInfo` | `cm_FileProperties` |
| `cm_FileLink` | `cm_SymLink` |
| `cm_FileNameColor` | `cm_OptionsColors` |
| `cm_GotoNextFile` | `cm_GoToNextEntry` |
| `cm_GotoPrevFile` | `cm_GoToPrevEntry` |
| `cm_GroupRename` | `cm_MultiRename` |
| `cm_GUISettings` | `cm_Options` |
| `cm_History_next` | `cm_ViewHistoryNext` |
| `cm_History_prev` | `cm_ViewHistoryPrev` |
| `cm_ListView` | `cm_BriefView` |
| `cm_LoadTab` | `cm_LoadTabs` |
| `cm_LogCmdLineParameters` | `cm_DebugShowCommandParameters` |
| `cm_MarkCopyNames` | `cm_CopyNamesToClip` |
| `cm_MarkExtension_check` | `cm_MarkCurrentExtension` |
| `cm_MarkExtension_uncheck` | `cm_UnmarkCurrentExtension` |
| `cm_MarkMarkGroup` | `cm_MarkPlus` |
| `cm_NetworkBrowser` | `cm_ManageConnections` |
| `cm_OpenDrive` | `cm_SrcOpenDrives` |
| `cm_OpenPathFromHistory` | `cm_DirHistory` |
| `cm_OpenTab` | `cm_NewTab` |
| `cm_OperationsLog` | `cm_ViewLogFile` |
| `cm_OptionsCheckForUpdate` | `cm_CheckForUpdates` |
| `cm_PackerConfig` | `cm_ConfigArchivers` |
| `cm_RefreshNoClear` | `cm_Refresh` |
| `cm_RenameNoAsk` | `cm_MoveNoConfirm` |
| `cm_RenameNoDialog` | `cm_RenameOnly` |
| `cm_RestoreTabs` | `cm_LoadTabs` |
| `cm_SaveTab` | `cm_SaveTabs` |
| `cm_SelectSave` | `cm_SaveSelection` |
| `cm_SetAllFileProperties` | `cm_SetFileProperties` |
| `cm_SetBookmarks` | `cm_AddDirToHotlist` |
| `cm_SetCurDir` | `cm_EditPath` |
| `cm_SetFileDate` | `cm_SetFileProperties` |
| `cm_SetHomeDir` | `cm_ChangeDirToHome` |
| `cm_SetLocale` | `cm_OptionsLanguage` |
| `cm_SetMarkSelection` | `cm_MarkPlus` |
| `cm_SetPath` | `cm_EditPath` |
| `cm_SetPathFromHistory` | `cm_DirHistory` |
| `cm_SetPathFromPanel` | `cm_TargetEqualSource` |
| `cm_SetTabOptionDirsInNewTab` | `cm_SetTabOptionLock` |
| `cm_SetTabOptionPathLocked` | `cm_SetTabOptionLockNoNavigation` |
| `cm_SetTabOptionPathResets` | `cm_SetTabOptionLockWithSubdirs` |
| `cm_ShortcutBar` | `cm_VisKeyButtons` |
| `cm_ShowContextMenu` | `cm_ContextMenu` |
| `cm_ShowCustomFieldsDialog` | `cm_OptionsColumns` |
| `cm_ShowDifferences` | `cm_CompareContents` |
| `cm_ShowFilter` | `cm_QuickFilter` |
| `cm_ShowFolderInfo` | `cm_FileProperties` |
| `cm_ShowMoveDialog` | `cm_Move` |
| `cm_ShowNewTabDialog` | `cm_NewTab` |
| `cm_SplitToFiles` | `cm_FileSpliter` |
| `cm_SyncDirList` | `cm_SyncDirs` |
| `cm_SyncSlaveDir` | `cm_TargetEqualSource` |
| `cm_UI_SetFont` | `cm_OptionsFonts` |
| `cm_UndoSelection` | `cm_RestoreSelection` |
| `cm_ViewFileDetails` | `cm_FileProperties` |
| `cm_WcxConfig` | `cm_ConfigArchivers` |
| `cm_ZoomIn` | `cm_MainFontZoomIn` |
| `cm_ZoomOut` | `cm_MainFontZoomOut` |
| `cm_LoggingSetup` | Preferences > Log |
| `cm_OptionsFileHotlist` | Preferences > Directory Hotlist |
| `cm_OptionsIcons` | Preferences > General |
| `cm_OptionsIgnoreList` | Preferences > Ignore List |
| `cm_OptionsLayout` | Preferences > General |
| `cm_OptionsLeftPanel` | Preferences > File Views |
| `cm_OptionsMisc` | Preferences > first page |
| `cm_OptionsPanel` | Preferences > File Views |
| `cm_OptionsRightPanel` | Preferences > File Views |


## Implemented

| Command | Behaviour |
|---|---|
| `cm_AddToStash` | Links the selected local files into the stash folder (cm_OpenStash); name clashes get " (2)", stashed files are skipped. |
| `cm_AirDrop` | Opens the AirDrop sheet for the selected local files. |
| `cm_Benchmark` | DC's hash benchmark: CRC32, MD5, SHA1, SHA256 and SHA512 each hash 256 MiB of random data; time and speed, fastest first. |
| `cm_ContextMenu` | Opens the file context menu at the entry under the cursor. |
| `cm_CopyNetNamesToClip` | Copies smb://, afp://, nfs:// or WebDAV URLs of files on mounted shares, and the URL of files in network panels. |
| `cm_DiskBenchmark` | Opens the Disk Benchmark (Tools menu) on the active panel's local folder: sequential write/read speed and random 4 KiB read/write IOPS, with Stop and guaranteed test-file cleanup. |
| `cm_EditScript` | Asks for a .lua file and opens it in the editor. |
| `cm_Eject` | Ejects (network shares: unmounts) the active panel's volume under /Volumes with diskutil; offers a forced eject when the volume is busy. |
| `cm_EmptyStash` | Deletes every link in the stash; the linked files stay. |
| `cm_ExecuteScript` | DC's command: the first parameter is the script, the rest become the Lua `arg` table; without parameters it behaves like cm_RunScript. |
| `cm_FocusTreeView` | Moves the focus between the folder tree and the file list (tree shown beside the files). |
| `cm_FTPDisconnect` | Closes the active panel's FTP/FTPS session, the only open one, or one the user picks. |
| `cm_FTPQuickConnect` | Opens the connect dialog with FTP selected. |
| `cm_GDriveConnect` | Opens the connect dialog with Google Drive selected. |
| `cm_GDriveDisconnect` | Same, for Google Drive. |
| `cm_GoToNextDrive` | Opens the next local drive in the active panel's drive list, wrapping around (network entries are skipped so no password prompt appears). |
| `cm_GoToPrevDrive` | Same, backwards. |
| `cm_MarkCurrentPath` | Selects every file in the folder of the file under the cursor (flat view). |
| `cm_MaximizePanel` | Gives the active panel 95% of the window; running it again restores the previous split. |
| `cm_MoveNoConfirm` | Moves the selection to the opposite panel without the dialog, overwriting existing files; refuses a move into the same folder. |
| `cm_OpenArchive` | Enters the folder, or opens the archive, under the cursor. |
| `cm_OpeniCloud` | Opens iCloud Drive in a new tab. |
| `cm_OptionsDirectoryHotlist_RemoveIrrelevant` | Lists the hotlist entries whose local folder no longer exists and removes them after confirmation. |
| `cm_RefreshNetwork` | Reloads saved connections into both drive lists and the Saved Connections menu. |
| `cm_RemoveFromStash` | Inside the stash, deletes the selected links; the linked files stay. |
| `cm_RevealInSystemFileManager` | Shows the selection, or the current folder, in Finder. |
| `cm_RunScript` | Asks for a .lua file and runs it behind a cancellable progress dialog. |
| `cm_SambaConnect` | Opens the connect dialog with SMB selected. |
| `cm_SambaDisconnect` | Same, for SMB. |
| `cm_SaveFileDetailsToFile` | Writes the cm_CopyFileDetailsToClip lines to a text file. |
| `cm_ScriptManager` | Opens the Script Manager: lists the Lua scripts in the scripts folder and creates, edits, runs, reveals or trashes them. |
| `cm_SetAllTabsOptionDirsInNewTab` | Locks every tab of a panel (DC side= or LeftTabs/RightTabs/... parameter). |
| `cm_SetAllTabsOptionNormal` | Unlocks every tab of a panel. |
| `cm_SetAllTabsOptionPathLocked` | Locks every tab of a panel and refuses folder changes. |
| `cm_SetAllTabsOptionPathResets` | Locks every tab of a panel, allowing folder changes that reset. |
| `cm_SetSortMode` | Maps DC's casesensitivity, foldermode, natural, special, newfiles and updatedfiles parameters onto the sort settings. |
| `cm_SFTPConnect` | Opens the connect dialog with SFTP selected. |
| `cm_SFTPDisconnect` | Same, for SFTP. |
| `cm_Share` | Shows the macOS Share picker for the selected local files. |
| `cm_ShowButtonMenu` | Toggles the toolbar (toolbar=on|off); treeview=on lists its buttons in a menu. |
| `cm_ShowDriveButtons` | Shows or hides the drive bar above both panels (classic header layout). |
| `cm_SortCaseSensitive` | Toggles case-sensitive name sorting and re-sorts both panels. |
| `cm_SortDescending` | Sorts the current column in descending order. |
| `cm_SortFolderFirst` | Toggles between folders first and folders mixed with files, then re-sorts both panels. |
| `cm_SwitchIgnoreList` | Turns the ignore list (Preferences > Ignore List) on or off and reloads both panels. |
| `cm_SyncChangeDir` | Synchronous navigation: the other panel follows into subfolders and back up until the panels stop matching. |
| `cm_ToggleFullscreenConsole` | Swaps the panels for a shell in the active folder, and back. |
| `cm_TransferLeft` | Shows in the left panel the entry under the cursor of the right panel (or the right panel's folder), as DC's DoTransferPath. |
| `cm_TransferRight` | Same, towards the right panel. |
| `cm_UniversalSingleDirectSort` | Sorts one panel by one column (DC panel=, column=, order=). |
| `cm_UnmarkCurrentPath` | Deselects every file in the folder of the file under the cursor. |
| `cm_WebDAVConnect` | Opens the connect dialog with WebDAV selected. |
| `cm_WebDAVDisconnect` | Same, for WebDAV/WebDAVS. |
| `cm_ZoomReset` | Resets the main font to its default size (14 pt). |

## Follow-ups

All resolved. #347–#351 implemented or aliased their commands, including the 14 DC commands that
were missing from the registry (stash, sharing, iCloud, Reveal in Finder and the tab options).
#352 decided that the port has no plugin host, so `cm_ConfigPlugins` and `cm_AddPlugin` are
won't-port (`docs/tasks/06_dsx_search_plugins.md`). `cm_ExecuteToolbarItem` is won't-port too.
No registered command is a stub any more.

## Won't port

| Command | Reason |
|---|---|
| `cm_AddPlugin` | ATBCmder has no plugin host (#352): DC's WCX/WDX/WFX/WLX plugins are native libraries for DC's plugin API, and archives, network file systems and viewers are built in. See docs/tasks/06. |
| `cm_ApplyFileCommand` | Not a Double Commander command; type the command in the command line instead. |
| `cm_ArchiveView` | Not a Double Commander command; opening a file as an archive is DC's cm_OpenArchive (#348). |
| `cm_CancelCopy` | Running operations are paused or cancelled from their progress dialog or the Operations viewer. |
| `cm_CancelFileOperation` | Running operations are paused or cancelled from their progress dialog or the Operations viewer. |
| `cm_CancelFileSearch` | Find Files has its own Cancel button. |
| `cm_ClientParameters` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ConfigPlugins` | ATBCmder has no plugin host (#352): DC's WCX/WDX/WFX/WLX plugins are native libraries for DC's plugin API, and archives, network file systems and viewers are built in. See docs/tasks/06. |
| `cm_CopyByPanel_1` | Not a Double Commander command and no defined behaviour to port. |
| `cm_CopyByPanel_2` | Not a Double Commander command and no defined behaviour to port. |
| `cm_CopyProgressCancel` | Running operations are paused or cancelled from their progress dialog or the Operations viewer. |
| `cm_CopyRightPanel` | Not a Double Commander command; cm_Copy already copies to the opposite panel. |
| `cm_Debug` | Developer-only placeholder with no user-facing behaviour. |
| `cm_DeleteFullFilesList` | Not a Double Commander command and no defined behaviour to port. |
| `cm_DeleteSelectedFilesList` | Not a Double Commander command and no defined behaviour to port. |
| `cm_DirectoryHotlistExpandAll` | Directory Hotlist editor action in DC, not a main-window command. |
| `cm_DirectoryHotlistInsert` | Directory Hotlist editor action in DC, not a main-window command. |
| `cm_DirectoryHotlistRefresh` | Directory Hotlist editor action in DC, not a main-window command. |
| `cm_DirectoryHotlistSortBy` | Directory Hotlist editor action in DC, not a main-window command. |
| `cm_DiskOperation` | Not a Double Commander command and no defined behaviour to port. |
| `cm_DownloadFiles` | Not a Double Commander command; cm_Copy downloads from a network panel. |
| `cm_DsxConfig` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_DsxOptions` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_EditCopy` | Internal-editor command in DC (feditor.pas); the editor and the Edit menu handle it. |
| `cm_EditCut` | Internal-editor command in DC (feditor.pas); the editor and the Edit menu handle it. |
| `cm_EditPaste` | Internal-editor command in DC (feditor.pas); the editor and the Edit menu handle it. |
| `cm_EditRedo` | Internal-editor command in DC (feditor.pas); the editor and the Edit menu handle it. |
| `cm_EditUndo` | Internal-editor command in DC (feditor.pas); the editor and the Edit menu handle it. |
| `cm_ExecuteDOSCommand` | DOS-specific; ATBCmder runs on macOS only. |
| `cm_ExecuteShellCommand` | Not a Double Commander command; type the command in the command line instead. |
| `cm_ExecuteToolbarItem` | DC-internal command that clicks a toolbar button by its ID (DC stores it when a button gets a hotkey); ATBCmder toolbar buttons have no IDs, and their commands take hotkeys directly. |
| `cm_ExpandAll` | Not a Double Commander command and no defined behaviour to port. |
| `cm_FilenameList` | Not a Double Commander command and no defined behaviour to port. |
| `cm_FilterByDate` | Not a Double Commander command; the quick filter (cm_QuickFilter) covers filtering. |
| `cm_FilterByExt` | Not a Double Commander command; the quick filter (cm_QuickFilter) covers filtering. |
| `cm_FilterByName` | Not a Double Commander command; the quick filter (cm_QuickFilter) covers filtering. |
| `cm_FilterByPattern` | Not a Double Commander command; the quick filter (cm_QuickFilter) covers filtering. |
| `cm_FilterClear` | Not a Double Commander command; the quick filter (cm_QuickFilter) covers filtering. |
| `cm_FindDupes` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ICoConfig` | Not a Double Commander command and no defined behaviour to port. |
| `cm_Index` | Not a Double Commander command and no defined behaviour to port. |
| `cm_InsertFileEntry` | Not a Double Commander command and no defined behaviour to port. |
| `cm_Install` | Not a Double Commander command and no defined behaviour to port. |
| `cm_InstallDSX` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_InstallDSXPlugin` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_MarkByAttr` | Not a Double Commander command; cm_MarkPlus selects by wildcard pattern. |
| `cm_MarkByContent` | Not a Double Commander command; Find Files searches by content. |
| `cm_MarkByDate` | Not a Double Commander command; cm_MarkPlus selects by wildcard pattern. |
| `cm_MarkBySize` | Not a Double Commander command; cm_MarkPlus selects by wildcard pattern. |
| `cm_MatchInSelection` | Not a Double Commander command and no defined behaviour to port. |
| `cm_MatchPattern` | Not a Double Commander command and no defined behaviour to port. |
| `cm_MouseOptions` | Not a Double Commander command; the port has no separate mouse settings. |
| `cm_NextField` | Not a Double Commander command; Tab moves focus between fields. |
| `cm_NextSelected` | Not a Double Commander command and no defined behaviour to port. |
| `cm_NextView` | Not a Double Commander command and no defined behaviour to port. |
| `cm_NoFilter` | Not a Double Commander command; the quick filter (cm_QuickFilter) covers filtering. |
| `cm_Numlock` | Mac keyboards have no Num Lock key. |
| `cm_OpenTabBarrier` | Not a Double Commander command and no defined behaviour to port. |
| `cm_OptionsDirectory_SortCheck` | Not a Double Commander command and no defined behaviour to port. |
| `cm_OptionsMenu` | Not a Double Commander command; the port has no menu settings page. |
| `cm_OptionsPlugins` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_OptionsTerminal` | Not a Double Commander command; the port has no terminal settings page. |
| `cm_OptionsTree` | Not a Double Commander command; the port has no tree view settings page. |
| `cm_PauseCopy` | Running operations are paused or cancelled from their progress dialog or the Operations viewer. |
| `cm_PluginsSetup` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_PrevField` | Not a Double Commander command; Shift+Tab moves focus between fields. |
| `cm_PrevView` | Not a Double Commander command and no defined behaviour to port. |
| `cm_Printer` | Not a Double Commander command and no defined behaviour to port. |
| `cm_QuickFilter_checkAll` | Not a Double Commander command and no defined behaviour to port. |
| `cm_QuickFilter_uncheckAll` | Not a Double Commander command and no defined behaviour to port. |
| `cm_QuickSearch_checkAll` | Not a Double Commander command and no defined behaviour to port. |
| `cm_QuickSearch_uncheckAll` | Not a Double Commander command and no defined behaviour to port. |
| `cm_RuntimeProperties` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SaveCommandLine` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SaveFilePosition` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SearchInNext` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SearchInPrev` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SendByEmail` | Not a Double Commander command; macOS sharing is DC's cm_Share (tracked separately). |
| `cm_SetExportCommand` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SetImportCommand` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SetNewDir` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SetRelativePath` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowCheckBoxes` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowExtendedByPattern` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowExtendedView` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowHorizontalTab` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowMenuBar` | Not a Double Commander command; the macOS menu bar cannot be hidden by an app. |
| `cm_ShowMessage` | Developer-only placeholder with no user-facing behaviour. |
| `cm_ShowMouseMessage` | Developer-only placeholder with no user-facing behaviour. |
| `cm_ShowPanel` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowPath` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowProgressBar` | Not a Double Commander command and no defined behaviour to port. |
| `cm_ShowString` | Developer-only placeholder with no user-facing behaviour. |
| `cm_ShowVerticalTabs` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SortBy` | Not a Double Commander command; use cm_SortByName, cm_SortByExt, cm_SortBySize, cm_SortByDate or cm_SortByAttr. |
| `cm_SortByByDefault` | Not a Double Commander command; use cm_SortByName, cm_SortByExt, cm_SortBySize, cm_SortByDate or cm_SortByAttr. |
| `cm_SortByContent` | Not a Double Commander command and no defined behaviour to port. |
| `cm_SortNone` | Not a Double Commander command; panels are always sorted by a column. |
| `cm_StopCopy` | Running operations are paused or cancelled from their progress dialog or the Operations viewer. |
| `cm_StringToFile` | Developer-only placeholder with no user-facing behaviour. |
| `cm_SyncWithExternal` | Not a Double Commander command and no defined behaviour to port. |
| `cm_Tag_Expand` | Not a Double Commander command and no defined behaviour to port. |
| `cm_Test` | Developer-only placeholder with no user-facing behaviour. |
| `cm_ToolbarRestoreDefault` | Not a Double Commander command and no defined behaviour to port. |
| `cm_Translate` | Not a Double Commander command and no defined behaviour to port. |
| `cm_TreeList_refresh` | Not a Double Commander command and no defined behaviour to port. |
| `cm_TwoDrives` | Not a Double Commander command and no defined behaviour to port. |
| `cm_UI_SetFont_defaults` | Not a Double Commander command and no defined behaviour to port. |
| `cm_UploadFiles` | Not a Double Commander command; cm_Copy uploads to a network panel. |
| `cm_ViewAllImages` | Not a Double Commander command and no defined behaviour to port. |
| `cm_Wave` | Developer-only placeholder with no user-facing behaviour. |
| `cm_WdxConfig` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_WfxConfig` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
| `cm_WlxConfig` | Not a Double Commander command; the port has no plugin host (see cm_ConfigPlugins). |
