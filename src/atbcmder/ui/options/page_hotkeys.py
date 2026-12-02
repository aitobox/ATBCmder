import logging

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QTableWidget,
    QTableWidgetItem, QPushButton, QDialog, QFormLayout, QLabel, QHeaderView, QDialogButtonBox, QLineEdit, QMessageBox
)
from PySide6.QtGui import QKeySequence
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import space
from atbcmder.utils.shortcut_formatter import format_dual_shortcut
from ..main_window_support import _safe_delete_later

logger = logging.getLogger(__name__)


def _cmd_desc(cmd: str) -> str:
    """Return a translated tooltip description for *cmd*."""
    _DESC = {
        "cm_ActivateTabByIndex": tr("Activate Tab By Index"),
        "cm_ActivateTabByIndex_1": tr("Activate Tab By Index 1"),
        "cm_ActivateTabByIndex_2": tr("Activate Tab By Index 2"),
        "cm_ActivateTabByIndex_3": tr("Activate Tab By Index 3"),
        "cm_ActivateTabByIndex_4": tr("Activate Tab By Index 4"),
        "cm_ActivateTabByIndex_5": tr("Activate Tab By Index 5"),
        "cm_ActivateTabByIndex_6": tr("Activate Tab By Index 6"),
        "cm_ActivateTabByIndex_7": tr("Activate Tab By Index 7"),
        "cm_ActivateTabByIndex_8": tr("Activate Tab By Index 8"),
        "cm_ActivateTabByIndex_9": tr("Activate Tab By Index 9"),
        "cm_AddFilenameToCmdLine": tr("Add Filename To Command Line"),
        "cm_AddNewSearch": tr("Add New Search"),
        "cm_AddPathAndFilenameToCmdLine": tr("Add Path And Filename To Command Line"),
        "cm_CalculateSpace": tr("Calculate Space"),
        "cm_CancelClose": tr("Cancel Close"),
        "cm_CompareContents": tr("Compare Contents"),
        "cm_ConfigDirHotList": tr("Config Directory Hot List"),
        "cm_ContextMenu": tr("Context Menu"),
        "cm_CopyLeftToRight": tr("Copy Left To Right"),
        "cm_CopyRightToLeft": tr("Copy Right To Left"),
        "cm_CopySamePanel": tr("Copy Same Panel"),
        "cm_CountDirContent": tr("Count Directory Content"),
        "cm_DoAnyCmCommand": tr("Do Any Cm Command"),
        "cm_EditComment": tr("Edit Comment"),
        "cm_EditFind": tr("Edit Find"),
        "cm_EditFindNext": tr("Edit Find Next"),
        "cm_EditFindPrevious": tr("Edit Find Previous"),
        "cm_EditSelectAll": tr("Edit Select All"),
        "cm_ExitViewer": tr("Exit Viewer"),
        "cm_FileExit": tr("File Exit"),
        "cm_FileProperties": tr("File Properties"),
        "cm_FileSave": tr("File Save"),
        "cm_Find": tr("Find"),
        "cm_FindNext": tr("Find Next"),
        "cm_FindPrev": tr("Find Previous"),
        "cm_FirstDifference": tr("First Difference"),
        "cm_FlatViewSel": tr("Flat View Selection"),
        "cm_FocusTreeView": tr("Focus Tree View"),
        "cm_Fullscreen": tr("Fullscreen"),
        "cm_Help": tr("Help"),
        "cm_HorizontalFilePanels": tr("Horizontal File Panels"),
        "cm_ImageCenter": tr("Image Center"),
        "cm_InvokeEditor": tr("Invoke Editor"),
        "cm_LastDifference": tr("Last Difference"),
        "cm_LastSearch": tr("Last Search"),
        "cm_LeftOpenDrives": tr("Left Open Drives"),
        "cm_LoadNamesFromFile": tr("Load Names From File"),
        "cm_MakeDir": tr("Make Directory"),
        "cm_MarkCurrentExtension": tr("Mark Current Extension"),
        "cm_NewSearch": tr("New Search"),
        "cm_NewSearchClearFilters": tr("New Search Clear Filters"),
        "cm_NextDifference": tr("Next Difference"),
        "cm_OpenArchive": tr("Open Archive"),
        "cm_OperationsViewer": tr("Operations Viewer"),
        "cm_PasteFromClipboard": tr("Paste From Clipboard"),
        "cm_PrevDifference": tr("Previous Difference"),
        "cm_Reload": tr("Reload"),
        "cm_ResetAll": tr("Reset All"),
        "cm_RightOpenDrives": tr("Right Open Drives"),
        "cm_Search": tr("Search"),
        "cm_ShellExecute": tr("Shell Execute"),
        "cm_ShowAsBin": tr("Show As Binary"),
        "cm_ShowAsBook": tr("Show As Book"),
        "cm_ShowAsDec": tr("Show As Decimal"),
        "cm_ShowAsHex": tr("Show As Hexadecimal"),
        "cm_ShowAsText": tr("Show As Text"),
        "cm_ShowCaret": tr("Show Caret"),
        "cm_ShowCmdLineHistory": tr("Show Command Line History"),
        "cm_ShowCode": tr("Show Code"),
        "cm_ShowGraphics": tr("Show Graphics"),
        "cm_ShowOffice": tr("Show Office"),
        "cm_ShowPlugins": tr("Show Plugins"),
        "cm_ShowTabsList": tr("Show Tabs List"),
        "cm_Start": tr("Start"),
        "cm_StretchImage": tr("Stretch Image"),
        "cm_StretchOnlyLarge": tr("Stretch Only Large"),
        "cm_TestArchive": tr("Test Archive"),
        "cm_ToggleFullscreenConsole": tr("Toggle Fullscreen Console"),
        "cm_TransferLeft": tr("Transfer Left"),
        "cm_TransferRight": tr("Transfer Right"),
        "cm_UnmarkCurrentExtension": tr("Unmark Current Extension"),
        "cm_ViewHistoryNext": tr("View History Next"),
        "cm_ViewHistoryPrev": tr("View History Previous"),
        "cm_WrapText": tr("Wrap Text"),
        "cm_About": tr("About ATBCmder"),
        "cm_AddDirToHotlist": tr("Add Current Directory to Hotlist"),
        "cm_AddPathToCmdLine": tr("Add Path to Command Line"),
        "cm_AllFileOperations": tr("Show All File Operations"),
        "cm_ApplyFileAttr": tr("Apply File Attributes"),
        "cm_ApplyFileCommand": tr("Apply File Command"),
        "cm_ArchiveView": tr("View Archive"),
        "cm_Backup": tr("Backup Files"),
        "cm_BackupRestore": tr("Restore Backup"),
        "cm_Benchmark": tr("System Benchmark"),
        "cm_BriefView": tr("Brief View Mode"),
        "cm_CalculateChecksum": tr("Calculate File Checksums"),
        "cm_CancelCopy": tr("Cancel Copy Operation"),
        "cm_CancelFileOperation": tr("Cancel Current File Operation"),
        "cm_CancelFileSearch": tr("Cancel File Search"),
        "cm_ChangeDir": tr("Change Directory"),
        "cm_ChangeDirToHome": tr("Go to Home Directory"),
        "cm_ChangeDirToParent": tr("Go to Parent Directory"),
        "cm_ChangeDirToRoot": tr("Go to Root Directory"),
        "cm_ChangeFileAttr": tr("Change File Attributes"),
        "cm_ChangePanelRoot": tr("Change Panel Root Directory"),
        "cm_Changelog": tr("View Changelog"),
        "cm_CheckForNewVersion": tr("Check for New Version"),
        "cm_CheckForUpdate": tr("Check for Updates"),
        "cm_ClearAll": tr("Clear All Selections"),
        "cm_ClientParameters": tr("Client Parameters"),
        "cm_CloseAllTabs": tr("Close All Tabs"),
        "cm_CloseOtherTabs": tr("Close Other Tabs"),
        "cm_CloseTab": tr("Close Current Tab"),
        "cm_CloseWindow": tr("Close Window"),
        "cm_CmdLineInPath": tr("Command Line in Current Path"),
        "cm_ColumnsView": tr("Columns View Mode"),
        "cm_Combine": tr("Combine Files"),
        "cm_CompareByContent": tr("Compare Files by Content"),
        "cm_CompareDirectories": tr("Compare Directories"),
        "cm_CompareFileEntries": tr("Compare File Entries"),
        "cm_CompareFiles": tr("Compare Files"),
        "cm_Copy": tr("Copy Files"),
        "cm_CopyByPanel_1": tr("Copy Using Panel 1"),
        "cm_CopyByPanel_2": tr("Copy Using Panel 2"),
        "cm_CopyDetails": tr("Copy File Details"),
        "cm_CopyDialog": tr("Show Copy Dialog"),
        "cm_CopyFileNameToClip": tr("Copy File Name to Clipboard"),
        "cm_CopyFullFilePathToClip": tr("Copy Full File Path to Clipboard"),
        "cm_CopyFullNamesToClip": tr("Copy Full Names to Clipboard"),
        "cm_CopyFullPath": tr("Copy Full Path"),
        "cm_CopyNames": tr("Copy Names"),
        "cm_CopyNamesToClip": tr("Copy Names to Clipboard"),
        "cm_CopyNoConfirm": tr("Copy Without Confirmation"),
        "cm_CopyProgressCancel": tr("Cancel Copy Progress"),
        "cm_CopyRightPanel": tr("Copy Right Panel"),
        "cm_CopyTabToOtherPanel": tr("Copy Tab to Other Panel"),
        "cm_CopyToClipboard": tr("Copy Selected to Clipboard"),
        "cm_CutToClipboard": tr("Cut Selected to Clipboard"),
        "cm_Debug": tr("Debug Mode"),
        "cm_Delete": tr("Delete Files"),
        "cm_DeleteFullFilesList": tr("Delete Full Files List"),
        "cm_DeleteSelectedFilesList": tr("Delete Selected Files List"),
        "cm_DirHistory": tr("Show Directory History"),
        "cm_DirHotList": tr("Show Directory Hotlist"),
        "cm_DirectoryHotlist": tr("Directory Hotlist"),
        "cm_DirectoryHotlistAdd": tr("Add to Directory Hotlist"),
        "cm_DirectoryHotlistConfigure": tr("Configure Directory Hotlist"),
        "cm_DirectoryHotlistExpandAll": tr("Expand All in Directory Hotlist"),
        "cm_DirectoryHotlistInsert": tr("Insert into Directory Hotlist"),
        "cm_DirectoryHotlistRefresh": tr("Refresh Directory Hotlist"),
        "cm_DirectoryHotlistSortBy": tr("Sort Directory Hotlist"),
        "cm_DiskBenchmark": tr("Disk Benchmark"),
        "cm_DiskOperation": tr("Disk Operation"),
        "cm_DownloadFiles": tr("Download Files"),
        "cm_Drives": tr("Show Drives List"),
        "cm_DsxConfig": tr("DSX Plugin Configuration"),
        "cm_DsxOptions": tr("DSX Plugin Options"),
        "cm_Duplicatetab": tr("Duplicate Current Tab"),
        "cm_Edit": tr("Edit File"),
        "cm_EditCopy": tr("Copy Selection"),
        "cm_EditCut": tr("Cut Selection"),
        "cm_EditNew": tr("Create and Edit New File"),
        "cm_EditPaste": tr("Paste from Clipboard"),
        "cm_EditPath": tr("Enter Full Path and Go"),
        "cm_EditPlainText": tr("Edit as Plain Text"),
        "cm_EditRedo": tr("Redo Last Action"),
        "cm_EditScript": tr("Edit Script"),
        "cm_EditUndo": tr("Undo Last Action"),
        "cm_Eject": tr("Eject Media"),
        "cm_EjectDisk": tr("Eject Disk"),
        "cm_EnableMaximizeWindow": tr("Enable Maximize Window"),
        "cm_EnableMinimizeWindow": tr("Enable Minimize Window"),
        "cm_EnableRestoreWindow": tr("Enable Restore Window"),
        "cm_Exchange": tr("Exchange Panels"),
        "cm_ExecuteDOSCommand": tr("Execute DOS Command"),
        "cm_ExecuteShellCommand": tr("Execute Shell Command"),
        "cm_Exit": tr("Exit Application"),
        "cm_ExitGracefully": tr("Exit Application Gracefully"),
        "cm_ExpandAll": tr("Expand All Directories"),
        "cm_ExportConfiguration": tr("Export Configuration"),
        "cm_ExtractFiles": tr("Extract Files from Archive"),
        "cm_ExtractFilesFromArchive": tr("Extract Files from Archive"),
        "cm_FTPConnect": tr("Connect to FTP Server"),
        "cm_FTPDisconnect": tr("Disconnect from FTP Server"),
        "cm_FTPQuickConnect": tr("Quick Connect to FTP"),
        "cm_FileAssoc": tr("File Associations"),
        "cm_FileAssociation": tr("Configure File Associations"),
        "cm_FileDiff": tr("Compare File Differences"),
        "cm_FileInfo": tr("Show File Information"),
        "cm_FileLink": tr("Create File Link"),
        "cm_FileNameColor": tr("Configure File Name Colors"),
        "cm_FileSearch": tr("Search for Files"),
        "cm_FilenameList": tr("Show Filename List"),
        "cm_FilterByDate": tr("Filter Files by Date"),
        "cm_FilterByExt": tr("Filter Files by Extension"),
        "cm_FilterByName": tr("Filter Files by Name"),
        "cm_FilterByPattern": tr("Filter Files by Pattern"),
        "cm_FilterClear": tr("Clear File Filter"),
        "cm_FindDupes": tr("Find Duplicate Files"),
        "cm_FlatView": tr("Toggle Flat View Mode"),
        "cm_FocusCmdLine": tr("Focus Command Line"),
        "cm_FocusOn safest": tr("Focus on Safest Item"),
        "cm_FocusSwap": tr("Swap Focus Between Panels"),
        "cm_FullScreen": tr("Toggle Full Screen"),
        "cm_GDriveConnect": tr("Connect to Google Drive"),
        "cm_GDriveDisconnect": tr("Disconnect from Google Drive"),
        "cm_GUISettings": tr("GUI Settings"),
        "cm_GoToFirst": tr("Go to First Item"),
        "cm_GoToHome": tr("Go to Home Directory"),
        "cm_GoToLast": tr("Go to Last Item"),
        "cm_GoToNext": tr("Go to Next Item"),
        "cm_GoToNextDrive": tr("Go to Next Drive"),
        "cm_GoToParent": tr("Go to Parent Directory"),
        "cm_GoToPrev": tr("Go to Previous Item"),
        "cm_GoToPrevDrive": tr("Go to Previous Drive"),
        "cm_GoToRoot": tr("Go to Root Directory"),
        "cm_GoToUp": tr("Go Up One Directory"),
        "cm_GotoNextFile": tr("Go to Next File"),
        "cm_GotoPrevFile": tr("Go to Previous File"),
        "cm_GroupRename": tr("Multi-Rename Group"),
        "cm_HardLink": tr("Create Hard Link"),
        "cm_HelpAbout": tr("About ATBCmder"),
        "cm_HelpContents": tr("Help Contents"),
        "cm_HelpIndex": tr("Help Index"),
        "cm_HelpKeyboard": tr("Keyboard Shortcuts Help"),
        "cm_History_next": tr("Next in History"),
        "cm_History_prev": tr("Previous in History"),
        "cm_ICoConfig": tr("Icon Configuration"),
        "cm_ImportConfiguration": tr("Import Configuration"),
        "cm_Index": tr("Help Index"),
        "cm_InsertFileEntry": tr("Insert File Entry"),
        "cm_Install": tr("Install Application/Plugin"),
        "cm_InstallDSX": tr("Install DSX Plugin"),
        "cm_InstallDSXPlugin": tr("Install DSX Plugin"),
        "cm_InternalViewer": tr("Open Internal Viewer"),
        "cm_Keyboard": tr("Keyboard Settings"),
        "cm_LeftOpen": tr("Open File in Left Panel"),
        "cm_ListView": tr("List View Mode"),
        "cm_LoadSelectionFromFile": tr("Load Selection from File"),
        "cm_LoadTab": tr("Load Tab"),
        "cm_LoadTabs": tr("Load Tabs from File"),
        "cm_LogCmdLineParameters": tr("Log Command Line Parameters"),
        "cm_LoggingSetup": tr("Logging Setup"),
        "cm_MarkByAttr": tr("Select by Attributes"),
        "cm_MarkByContent": tr("Select by Content"),
        "cm_MarkByDate": tr("Select by Date"),
        "cm_MarkBySize": tr("Select by Size"),
        "cm_MarkCopyNames": tr("Copy Selected File Names"),
        "cm_MarkCurrentExt": tr("Select All with Current Extension"),
        "cm_MarkCurrentName": tr("Select All with Current Name"),
        "cm_MarkEverything": tr("Select Everything"),
        "cm_MarkExtension_check": tr("Select by Extension (Check)"),
        "cm_MarkExtension_uncheck": tr("Select by Extension (Uncheck)"),
        "cm_MarkGroup": tr("Select Group by Pattern"),
        "cm_MarkInvert": tr("Invert Selection"),
        "cm_MarkMarkAll": tr("Select All Items"),
        "cm_MarkMarkGroup": tr("Select Group"),
        "cm_MarkMinus": tr("Deselect Group by Pattern"),
        "cm_MarkPlus": tr("Select Group by Pattern"),
        "cm_MarkUnmarkAll": tr("Deselect All Items"),
        "cm_MatchInSelection": tr("Match in Selection"),
        "cm_MatchPattern": tr("Match Pattern"),
        "cm_MaximizePanel": tr("Maximize Current Panel"),
        "cm_MaximizeWindow": tr("Maximize Window"),
        "cm_MinimizeWindow": tr("Minimize Window"),
        "cm_MkDir": tr("Create Directory"),
        "cm_MouseOptions": tr("Mouse Options"),
        "cm_Move": tr("Move Files"),
        "cm_MoveNoConfirm": tr("Move Without Confirmation"),
        "cm_MoveTabLeft": tr("Move Tab Left"),
        "cm_MoveTabRight": tr("Move Tab Right"),
        "cm_MoveTabToOtherPanel": tr("Move Tab to Other Panel"),
        "cm_MultiRename": tr("Multi-Rename Tool"),
        "cm_NetworkBrowser": tr("Network Browser"),
        "cm_NetworkConnect": tr("Connect to Network Drive"),
        "cm_NetworkDisconnect": tr("Disconnect from Network Drive"),
        "cm_NewTab": tr("Open New Tab"),
        "cm_NewTabLeft": tr("Open New Tab in Left Panel"),
        "cm_NewTabRight": tr("Open New Tab in Right Panel"),
        "cm_NextField": tr("Go to Next Field"),
        "cm_NextSelected": tr("Go to Next Selected Item"),
        "cm_NextTab": tr("Go to Next Tab"),
        "cm_NextTabCtrl": tr("Go to Next Tab (Ctrl)"),
        "cm_NextView": tr("Switch to Next View Mode"),
        "cm_NoFilter": tr("Clear File Filter"),
        "cm_Numlock": tr("Toggle Numlock"),
        "cm_Open": tr("Open File/Directory"),
        "cm_OpenAssoc": tr("Open with Associated Application"),
        "cm_OpenDrive": tr("Open Drive Selection"),
        "cm_OpenPathFromHistory": tr("Open Path from History"),
        "cm_OpenTab": tr("Open New Tab"),
        "cm_OpenTabBarrier": tr("Open Tab Barrier"),
        "cm_OperationsConfig": tr("File Operations Configuration"),
        "cm_OperationsLog": tr("View Operations Log"),
        "cm_OperationsPanel": tr("View Operations Panel"),
        "cm_Options": tr("Open Options Dialog"),
        "cm_OptionsButtons": tr("Configure Button Bar"),
        "cm_OptionsCheckForUpdate": tr("Check for Updates Options"),
        "cm_OptionsColors": tr("Configure Colors"),
        "cm_OptionsColumns": tr("Configure Custom Columns"),
        "cm_OptionsDirectoryHotlist": tr("Configure Directory Hotlist"),
        "cm_OptionsDirectoryHotlist_RemoveIrrelevant": tr("Remove Irrelevant Hotlist Entries"),
        "cm_OptionsDirectory_SortCheck": tr("Configure Directory Sorting"),
        "cm_OptionsEditor": tr("Configure Editor"),
        "cm_OptionsFavorites": tr("Configure Favorites"),
        "cm_OptionsFileAssociations": tr("Configure File Associations"),
        "cm_OptionsFileHotlist": tr("Configure File Hotlist"),
        "cm_OptionsFileOperations": tr("Configure File Operations"),
        "cm_OptionsFonts": tr("Configure Fonts"),
        "cm_OptionsHotKeys": tr("Configure Hotkeys"),
        "cm_OptionsIcons": tr("Configure Icons"),
        "cm_OptionsIgnoreList": tr("Configure Ignore List"),
        "cm_OptionsLanguage": tr("Configure Language"),
        "cm_OptionsLayout": tr("Configure Layout"),
        "cm_OptionsLeftPanel": tr("Configure Left Panel"),
        "cm_OptionsMenu": tr("Configure Menu"),
        "cm_OptionsMisc": tr("Configure Miscellaneous Options"),
        "cm_OptionsPanel": tr("Configure Panels"),
        "cm_OptionsPlugins": tr("Configure Plugins"),
        "cm_OptionsPreview": tr("Configure Preview"),
        "cm_OptionsRightPanel": tr("Configure Right Panel"),
        "cm_OptionsTabs": tr("Configure Tabs"),
        "cm_OptionsTerminal": tr("Configure Terminal"),
        "cm_OptionsToolbar": tr("Configure Toolbar"),
        "cm_OptionsTree": tr("Configure Tree View"),
        "cm_OptionsView": tr("Configure View Options"),
        "cm_OptionsViewer": tr("Configure Viewer"),
        "cm_PackFiles": tr("Pack Files into Archive"),
        "cm_PackerConfig": tr("Configure Packer Plugins"),
        "cm_PauseCopy": tr("Pause Copy Operation"),
        "cm_PluginsSetup": tr("Setup Plugins"),
        "cm_PrevField": tr("Go to Previous Field"),
        "cm_PrevTab": tr("Go to Previous Tab"),
        "cm_PrevTabCtrl": tr("Go to Previous Tab (Ctrl)"),
        "cm_PrevView": tr("Switch to Previous View Mode"),
        "cm_Printer": tr("Print File"),
        "cm_Properties": tr("Show File Properties"),
        "cm_QuickFilter": tr("Quick Filter"),
        "cm_SrcAllFiles": tr("Show All Files"),
        "cm_SrcUserDef": tr("Show Custom Files"),
        "cm_QuickFilter_checkAll": tr("Quick Filter: Check All"),
        "cm_QuickFilter_uncheckAll": tr("Quick Filter: Uncheck All"),
        "cm_QuickOptions": tr("Quick Options Menu"),
        "cm_QuickSearch": tr("Quick Search"),
        "cm_QuickSearch_checkAll": tr("Quick Search: Check All"),
        "cm_QuickSearch_uncheckAll": tr("Quick Search: Uncheck All"),
        "cm_QuickView": tr("Toggle Quick View Panel"),
        "cm_Refresh": tr("Refresh Active Panel"),
        "cm_RefreshNetwork": tr("Refresh Network Drive"),
        "cm_RefreshNoClear": tr("Refresh Without Clearing Selection"),
        "cm_Rename": tr("Rename File"),
        "cm_RenameNoDialog": tr("Rename File In-Place"),
        "cm_RestoreSelection": tr("Restore Previous Selection"),
        "cm_RestoreTabs": tr("Restore Tabs"),
        "cm_RestoreWindow": tr("Restore Window"),
        "cm_ReverseOrder": tr("Reverse Sorting Order"),
        "cm_RightOpen": tr("Open File in Right Panel"),
        "cm_RunScript": tr("Run Script"),
        "cm_RunTerm": tr("Open Terminal Window"),
        "cm_RuntimeProperties": tr("View Runtime Properties"),
        "cm_SFTPConnect": tr("Connect to SFTP Server"),
        "cm_SFTPDisconnect": tr("Disconnect from SFTP Server"),
        "cm_SambaConnect": tr("Connect to Samba Share"),
        "cm_SambaDisconnect": tr("Disconnect from Samba Share"),
        "cm_SaveCommandLine": tr("Save Command Line History"),
        "cm_SaveFilePosition": tr("Save File Position"),
        "cm_SaveSelection": tr("Save Current Selection"),
        "cm_SaveSelectionToFile": tr("Save Selection to File"),
        "cm_SaveTab": tr("Save Tab"),
        "cm_SaveTabs": tr("Save All Tabs"),
        "cm_ScriptManager": tr("Script Manager"),
        "cm_SearchInFiles": tr("Search in Files"),
        "cm_SearchInNext": tr("Search in Next Item"),
        "cm_SearchInPrev": tr("Search in Previous Item"),
        "cm_SelectAll": tr("Select All Files"),
        "cm_SelectOrDeselectFile": tr("Toggle File Selection"),
        "cm_SelectSave": tr("Save Selection State"),
        "cm_SemanticFilter": tr("Semantic Filter"),
        "cm_SendByEmail": tr("Send Selected via Email"),
        "cm_SetAllFileProperties": tr("Set All File Properties"),
        "cm_SetBookmarks": tr("Set Bookmarks"),
        "cm_SetCurDir": tr("Set Current Directory"),
        "cm_SetExportCommand": tr("Set Export Command"),
        "cm_SetFileDate": tr("Set File Date/Time"),
        "cm_SetFileProperties": tr("Set File Properties"),
        "cm_SetHomeDir": tr("Set Home Directory"),
        "cm_SetImportCommand": tr("Set Import Command"),
        "cm_SetLocale": tr("Set Application Locale"),
        "cm_SetMarkSelection": tr("Set Mark Selection"),
        "cm_SetNewDir": tr("Set New Directory"),
        "cm_SetPath": tr("Set Path"),
        "cm_SetPathFromHistory": tr("Set Path from History"),
        "cm_SetPathFromPanel": tr("Set Path from Panel"),
        "cm_SetRelativePath": tr("Set Relative Path"),
        "cm_SetTabOptionLock": tr("Lock This Tab"),
        "cm_SetTabOptionLockNoNavigation": tr("Lock Tab (No Navigation)"),
        "cm_SetTabOptionLockWithSubdirs": tr("Lock Tab (Directory Changes Allowed)"),
        "cm_SetTabOptionNormal": tr("Unlock Tab"),
        "cm_ShortcutBar": tr("Show Shortcut Bar"),
        "cm_ShowButtons": tr("Show Buttons"),
        "cm_ShowCheckBoxes": tr("Show Checkboxes"),
        "cm_ShowCommandLine": tr("Show Command Line"),
        "cm_ShowContextMenu": tr("Show Context Menu"),
        "cm_ShowCopyDialog": tr("Show Copy Dialog"),
        "cm_ShowCustomFieldsDialog": tr("Show Custom Fields Dialog"),
        "cm_ShowDifferences": tr("Show Differences"),
        "cm_ShowDirTree": tr("Show Directory Tree Panel"),
        "cm_ShowDriveButtons": tr("Show Drive Buttons"),
        "cm_ShowExtendedByPattern": tr("Show Extended Selection by Pattern"),
        "cm_ShowExtendedView": tr("Show Extended View"),
        "cm_ShowFilter": tr("Show Filter"),
        "cm_ShowFolderInfo": tr("Show Folder Information"),
        "cm_ShowHiddenFiles": tr("Toggle Hidden Files"),
        "cm_ShowHorizontalTab": tr("Show Horizontal Tabs"),
        "cm_ShowLog": tr("Show Operations Log"),
        "cm_ShowMenuBar": tr("Show Menu Bar"),
        "cm_ShowMessage": tr("Show Message"),
        "cm_ShowMouseMessage": tr("Show Mouse Message"),
        "cm_ShowMoveDialog": tr("Show Move Dialog"),
        "cm_ShowNewTabDialog": tr("Show New Tab Dialog"),
        "cm_ShowOptions": tr("Show Options Dialog"),
        "cm_ShowPanel": tr("Show Panel"),
        "cm_ShowPath": tr("Show Path"),
        "cm_ShowProgressBar": tr("Show Progress Bar"),
        "cm_ShowQuickFilter": tr("Show Quick Filter Bar"),
        "cm_ShowRenameDialog": tr("Show Rename Dialog"),
        "cm_ShowStatusBar": tr("Show Status Bar"),
        "cm_ShowString": tr("Show String"),
        "cm_ShowSysFiles": tr("Toggle System Files"),
        "cm_ShowSysInfo": tr("Show System Information"),
        "cm_ShowTabBar": tr("Show Tab Bar"),
        "cm_ShowTabOptions": tr("Show Tab Options"),
        "cm_ShowTabs": tr("Show Tabs"),
        "cm_ShowTreePanel": tr("Show Tree Panel"),
        "cm_ShowVerticalTabs": tr("Show Vertical Tabs"),
        "cm_SortBy": tr("Sort By..."),
        "cm_SortByAttr": tr("Sort by Attributes"),
        "cm_SortByByDefault": tr("Sort by Default"),
        "cm_SortByContent": tr("Sort by Content"),
        "cm_SortByDate": tr("Sort by Date"),
        "cm_SortByExt": tr("Sort by Extension"),
        "cm_SortByName": tr("Sort by Name"),
        "cm_SortBySize": tr("Sort by Size"),
        "cm_SortCaseSensitive": tr("Case Sensitive Sorting"),
        "cm_SortDescending": tr("Sort Descending"),
        "cm_SortFolderFirst": tr("Sort Folders First"),
        "cm_SortNone": tr("No Sorting"),
        "cm_SortReverse": tr("Reverse Sort Order"),
        "cm_Split": tr("Split File"),
        "cm_SplitToFiles": tr("Split to Files"),
        "cm_StopCopy": tr("Stop Copy Operation"),
        "cm_StringToFile": tr("Write String to File"),
        "cm_SwitchPanel": tr("Switch to Other Panel"),
        "cm_SymLink": tr("Create Symbolic Link"),
        "cm_SyncDirList": tr("Synchronize Directory List"),
        "cm_SyncDirs": tr("Synchronize Directories"),
        "cm_SyncSlaveDir": tr("Synchronize Slave Directory"),
        "cm_SyncWithExternal": tr("Synchronize with External Tool"),
        "cm_TabsList": tr("Show Tabs List"),
        "cm_TabsPopup": tr("Show Tabs Popup"),
        "cm_Tag_Expand": tr("Expand Tag"),
        "cm_TargetEqualSource": tr("Set Target Directory Equal to Source"),
        "cm_Test": tr("Test Current Selection"),
        "cm_ThumbnailsView": tr("Thumbnails View Mode"),
        "cm_ToggleBetweenPanels": tr("Toggle Between Panels"),
        "cm_ToggleHidden": tr("Toggle Hidden Files"),
        "cm_ToggleLockTab": tr("Lock / Unlock Current Tab"),
        "cm_ToggleShowHide": tr("Toggle Show/Hide Files"),
        "cm_ToolBar": tr("Show Toolbar"),
        "cm_ToolbarRestoreDefault": tr("Restore Default Toolbar"),
        "cm_Translate": tr("Translate Application"),
        "cm_TreeList_refresh": tr("Refresh Tree List"),
        "cm_TreeView": tr("Tree View Mode"),
        "cm_TwoDrives": tr("Show Two Drives"),
        "cm_UI_SetFont": tr("Set UI Font"),
        "cm_UI_SetFont_defaults": tr("Restore Default UI Font"),
        "cm_UndoSelection": tr("Undo Last Selection"),
        "cm_UnmarkCurrentExt": tr("Deselect All with Current Extension"),
        "cm_UnmarkCurrentName": tr("Deselect All with Current Name"),
        "cm_UnmarkEverything": tr("Deselect Everything"),
        "cm_UnmarkGroup": tr("Deselect Group by Pattern"),
        "cm_UploadFiles": tr("Upload Files"),
        "cm_VerifyChecksum": tr("Verify Checksums"),
        "cm_View": tr("View File"),
        "cm_ViewAllImages": tr("View All Images"),
        "cm_ViewFileDetails": tr("View File Details"),
        "cm_VisButtonbar": tr("Toggle Button Bar Visibility"),
        "cm_VisitHomepage": tr("Visit Homepage"),
        "cm_Wave": tr("Play Wave File"),
        "cm_WcxConfig": tr("WCX Plugin Configuration"),
        "cm_WdxConfig": tr("WDX Plugin Configuration"),
        "cm_WebDAVConnect": tr("Connect to WebDAV"),
        "cm_WebDAVDisconnect": tr("Disconnect from WebDAV"),
        "cm_WfxConfig": tr("WFX Plugin Configuration"),
        "cm_Wipe": tr("Secure Delete (Wipe) Files"),
        "cm_WlxConfig": tr("WLX Plugin Configuration"),
        "cm_ZoomIn": tr("Zoom In"),
        "cm_ZoomOut": tr("Zoom Out"),
        "cm_ZoomReset": tr("Reset Zoom"),
    }
    desc = _DESC.get(cmd)
    if desc is not None:
        return desc

    try:
        from atbcmder.core.commands import get_registry
        info = get_registry().get_info(cmd)
        if info and info.description:
            return tr(info.description)  # i18n: dynamic
    except Exception as exc:  # Falls back to the raw command name.
        logger.debug("Registry description lookup failed for %s: %s", cmd, exc)

    if cmd.startswith("cm_"):
        import re
        name = cmd[3:]
        # Split CamelCase: "CalculateSpace" -> "Calculate Space"
        parts = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', name)
        # Handle consecutive capitals if any (e.g. FTPConnect -> FTP Connect)
        parts = re.sub(r'([A-Z])([A-Z][a-z])', r'\1 \2', parts)
        parts = parts.replace("_", " ")
        # Call tr() so if a translation is added later, it will be translated
        return tr(parts.strip())  # i18n: dynamic
        
    return cmd

class HotkeysPage(QWidget):
    """Hotkeys Preferences Page."""

    page_title: str = "Hotkeys"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.mgr = HotkeyManager()
        self._bindings = {}  # Local copy for draft edits: context -> {key: command}
        self._init_ui()
        self.load_settings()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(space("md"))

        # Context selector
        ctx_layout = QHBoxLayout()
        self._ctx_label = QLabel()
        ctx_layout.addWidget(self._ctx_label)
        self.context_combo = QComboBox(self)
        # Context items are keys — we add them with data so we can translate the display text
        for ctx in ["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]:
            self.context_combo.addItem(ctx, ctx)
        self.context_combo.currentIndexChanged.connect(self._on_context_changed)
        ctx_layout.addWidget(self.context_combo)
        ctx_layout.addStretch()
        layout.addLayout(ctx_layout)

        # Filter input
        self._filter_input = QLineEdit(self)
        self._filter_input.setClearButtonEnabled(True)
        self._filter_input.textChanged.connect(self._on_filter)
        layout.addWidget(self._filter_input)

        # Table of hotkeys
        table_layout = QHBoxLayout()
        self.table = QTableWidget(self)
        self.table.setColumnCount(4)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 210)
        self.table.setColumnWidth(2, 125)
        self.table.setColumnWidth(3, 125)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.doubleClicked.connect(self._on_edit)
        table_layout.addWidget(self.table)

        # Action buttons
        btn_layout = QVBoxLayout()
        self.edit_btn = QPushButton(self)
        self.edit_btn.clicked.connect(self._on_edit)

        self.remove_btn = QPushButton(self)
        self.remove_btn.clicked.connect(self._on_remove)

        self.reset_btn = QPushButton(self)
        self.reset_btn.clicked.connect(self._on_reset)

        btn_layout.addWidget(self.edit_btn)
        btn_layout.addWidget(self.remove_btn)
        btn_layout.addWidget(self.reset_btn)
        btn_layout.addStretch()

        table_layout.addLayout(btn_layout)
        layout.addLayout(table_layout)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._ctx_label.setText(tr("Hotkey Context:"))
        self._filter_input.setPlaceholderText(tr("Filter commands..."))
        self.table.setHorizontalHeaderLabels([tr("Command"), tr("Description"), tr("Primary Shortcut"), tr("Secondary Shortcut")])
        self.edit_btn.setText(tr("Edit..."))
        self.remove_btn.setText(tr("Clear Shortcuts"))
        self.reset_btn.setText(tr("Reset Defaults"))

        ctx_map = {
            "Main": tr("Main"),
            "FilePanel": tr("File Panel"),
            "Viewer": tr("Viewer"),
            "Editor": tr("Editor"),
            "Differ": tr("Differ"),
            "FindFiles": tr("Find Files"),
            "MultiRename": tr("Multi-Rename Tool")
        }
        for i in range(self.context_combo.count()):
            key = self.context_combo.itemData(i)
            if key in ctx_map:
                self.context_combo.setItemText(i, ctx_map[key])

        # Refresh descriptions and tooltips on visible rows
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item:
                desc_text = _cmd_desc(item.text())
                item.setToolTip(desc_text)
                desc_item = self.table.item(row, 1)
                if desc_item:
                    desc_item.setText(desc_text)
                    desc_item.setToolTip(desc_text)

    def load_settings(self) -> None:
        # Load local copy from HotkeyManager
        self._bindings = {
            ctx: self.mgr.all_bindings(ctx)
            for ctx in ["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]
        }
        self._on_context_changed(self.context_combo.currentIndex())

    def _on_context_changed(self, index: int) -> None:
        if isinstance(index, int):
            if index < 0:
                return
            context = self.context_combo.itemData(index)
        else:
            context = index
            
        self.table.setRowCount(0)
        bindings = self._bindings.get(context, {})
        
        # Group keys by command (deduplicating normalized representations)
        cmd_to_keys = {}
        for key, cmd in bindings.items():
            norm_key = HotkeyManager._normalize_key(key)
            if not norm_key:
                continue
            if cmd not in cmd_to_keys:
                cmd_to_keys[cmd] = []
            existing_norms = [HotkeyManager._normalize_key(k).lower() for k in cmd_to_keys[cmd]]
            if norm_key.lower() not in existing_norms:
                cmd_to_keys[cmd].append(norm_key)
            
        from atbcmder.core.cmd_registry import get_registry
        reg = get_registry()
        implemented = set(reg.list_implemented())
        # Keep any already-bound legacy commands visible so existing user configs
        # remain inspectable and editable without data loss.
        all_cmds = sorted(implemented | set(cmd_to_keys.keys()))
        
        for row, cmd in enumerate(all_cmds):
            self.table.insertRow(row)
            
            desc_text = _cmd_desc(cmd)
            cmd_item = QTableWidgetItem(cmd)
            cmd_item.setToolTip(desc_text)
            self.table.setItem(row, 0, cmd_item)
            
            desc_item = QTableWidgetItem(desc_text)
            desc_item.setToolTip(desc_text)
            self.table.setItem(row, 1, desc_item)
            
            keys = cmd_to_keys.get(cmd, [])
            pri_key = keys[0] if len(keys) > 0 else ""
            sec_key = keys[1] if len(keys) > 1 else ""
            if sec_key and HotkeyManager._normalize_key(sec_key).lower() == HotkeyManager._normalize_key(pri_key).lower():
                sec_key = ""
            
            pri_item = QTableWidgetItem(pri_key)
            if pri_key:
                pri_item.setToolTip(format_dual_shortcut(pri_key))
            sec_item = QTableWidgetItem(sec_key)
            if sec_key:
                sec_item.setToolTip(format_dual_shortcut(sec_key))
            
            self.table.setItem(row, 2, pri_item)
            self.table.setItem(row, 3, sec_item)
            
        self._on_filter(self._filter_input.text())

    def _on_filter(self, text: str) -> None:
        """Show/hide rows matching *text* (case-insensitive substring)."""
        needle = text.lower()
        for row in range(self.table.rowCount()):
            if not needle:
                self.table.setRowHidden(row, False)
                continue
                
            cmd = self.table.item(row, 0)
            desc = self.table.item(row, 1)
            pri = self.table.item(row, 2)
            sec = self.table.item(row, 3)
            
            match = False
            for item in (cmd, desc, pri, sec):
                if item and needle in item.text().lower():
                    match = True
                    break
                    
            self.table.setRowHidden(row, not match)

    def _on_edit(self) -> None:
        selected = self.table.selectedRanges()
        if not selected:
            return
        row = selected[0].topRow()
        cmd = self.table.item(row, 0).text()
        pri_key = self.table.item(row, 2).text()
        sec_key = self.table.item(row, 3).text()

        ctx = self.context_combo.currentData()
        dlg = HotkeyEditDialog(ctx, cmd, pri_key, sec_key, parent=self)
        try:
            accepted = dlg.exec() == QDialog.DialogCode.Accepted
            if accepted:
                _, new_pri, new_sec = dlg.get_data()
        finally:
            _safe_delete_later(dlg)
        if accepted:
            # Check for conflict
            for check_key in [new_pri, new_sec]:
                if check_key and check_key in self._bindings[ctx] and self._bindings[ctx][check_key] != cmd:
                    existing_cmd = self._bindings[ctx][check_key]
                    reply = QMessageBox.question(
                        self,
                        tr("Shortcut Conflict"),
                        safe_tr("The shortcut '%s' is already assigned to '%s' in this context.\nDo you want to overwrite it?", check_key, existing_cmd),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No
                    )
                    if reply != QMessageBox.StandardButton.Yes:
                        return

            # Unbind old keys for this cmd
            keys_to_remove = [k for k, v in self._bindings[ctx].items() if v == cmd]
            for k in keys_to_remove:
                self._bindings[ctx].pop(k, None)
                
            # Bind new keys
            if new_pri:
                self._bindings[ctx][new_pri] = cmd
            if new_sec and HotkeyManager._normalize_key(new_sec).lower() != HotkeyManager._normalize_key(new_pri).lower():
                self._bindings[ctx][new_sec] = cmd
                
            self._on_context_changed(self.context_combo.currentIndex())

    def _on_remove(self) -> None:
        selected = self.table.selectedRanges()
        if not selected:
            return
        row = selected[0].topRow()
        cmd = self.table.item(row, 0).text()
        ctx = self.context_combo.currentData()
        
        # Unbind old keys for this cmd
        keys_to_remove = [k for k, v in self._bindings[ctx].items() if v == cmd]
        for k in keys_to_remove:
            self._bindings[ctx].pop(k, None)
            
        self._on_context_changed(self.context_combo.currentIndex())

    def _on_reset(self) -> None:
        # Reset current context's bindings to built-in defaults from CommandRegistry
        from atbcmder.core.cmd_registry import get_registry
        reg = get_registry()
        ctx = self.context_combo.currentData()
        
        default_ctx_bindings = {}
        for cmd_id in (reg.list_implemented() or reg.list_all()):
            info = reg.get_info(cmd_id)
            if info and info.default_shortcuts and info.hotkey_context == ctx:
                for key in info.default_shortcuts:
                    norm_key = HotkeyManager._normalize_key(key)
                    default_ctx_bindings[norm_key] = cmd_id
        
        self._bindings[ctx] = default_ctx_bindings
        self._on_context_changed(self.context_combo.currentIndex())

    def save_settings(self) -> None:
        from atbcmder.core.cmd_registry import get_registry
        reg = get_registry()

        # 1. Compute default bindings for all contexts from CommandRegistry
        defaults = {}
        for cmd_id in (reg.list_implemented() or reg.list_all()):
            info = reg.get_info(cmd_id)
            if info and info.default_shortcuts:
                ctx = info.hotkey_context
                if ctx not in defaults:
                    defaults[ctx] = {}
                for key in info.default_shortcuts:
                    defaults[ctx][HotkeyManager._normalize_key(key)] = cmd_id

        # 2. Update HotkeyManager active bindings and user overrides
        for ctx, cur_bindings in self._bindings.items():
            self.mgr._bindings[ctx] = dict(cur_bindings)
            def_bindings = defaults.get(ctx, {})

            overrides = {}
            for key, def_cmd in def_bindings.items():
                cur_cmd = cur_bindings.get(key)
                if cur_cmd is None:
                    overrides[key] = ""
                elif cur_cmd != def_cmd:
                    overrides[key] = cur_cmd

            for key, cur_cmd in cur_bindings.items():
                if key not in def_bindings:
                    if cur_cmd:
                        overrides[key] = cur_cmd

            if overrides:
                self.mgr._user_overrides[ctx] = overrides
            else:
                self.mgr._user_overrides.pop(ctx, None)

        # 3. Save to atbcmder_hotkeys.xml
        self.mgr.save_user_hotkeys()

        # 4. Emit signal to notify interested components (e.g. MainWindow menu)
        from atbcmder.core.hotkeys import HotkeySignals
        HotkeySignals().hotkeys_changed.emit()


class HotkeyEditDialog(QDialog):
    def __init__(self, context: str, command: str, primary_key: str = "", secondary_key: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(350)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        from atbcmder.ui.options.page_general import _MacAwareKeySequenceEdit
        self.primary_edit = _MacAwareKeySequenceEdit(self)
        # Limit to a single key chord (modifiers + one base key pressed simultaneously).
        # The default maximumSequenceLength=4 allows sequential multi-chord sequences
        # (e.g., pressing Ctrl+H then Alt+J records "Ctrl+H, Alt+J"), which breaks
        # matching against single-chord hotkey bindings stored in HotkeyManager.
        self.primary_edit.setMaximumSequenceLength(1)
        if primary_key:
            self.primary_edit.setKeySequence(QKeySequence(primary_key))

        self.secondary_edit = _MacAwareKeySequenceEdit(self)
        self.secondary_edit.setMaximumSequenceLength(1)
        if secondary_key:
            self.secondary_edit.setKeySequence(QKeySequence(secondary_key))

        # Just display the command and its description
        desc = _cmd_desc(command)
        self.command_label_value = QLabel(f"{command} - {desc}")
        # Store raw command for get_data
        self._raw_command = command

        self._primary_label = QLabel()
        self._secondary_label = QLabel()
        self._command_label = QLabel()

        form.addRow(self._command_label, self.command_label_value)
        form.addRow(self._primary_label, self.primary_edit)
        form.addRow(self._secondary_label, self.secondary_edit)
        layout.addLayout(form)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self
        )
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Edit Hotkey"))
        self._command_label.setText(tr("Command:"))
        self._primary_label.setText(tr("Primary Shortcut:"))
        self._secondary_label.setText(tr("Secondary Shortcut:"))
        self.command_label_value.setText(f"{self._raw_command} - {_cmd_desc(self._raw_command)}")

    def get_data(self) -> tuple[str, str, str]:
        cmd = self._raw_command
        seq_pri = self.primary_edit.keySequence().toString()
        seq_sec = self.secondary_edit.keySequence().toString()

        # Delegate normalization to HotkeyManager (handles 'Cmd+' -> 'Ctrl+' anywhere
        # in the string, not just at the start, for robustness).
        from atbcmder.core.hotkeys import HotkeyManager
        seq_pri = HotkeyManager._normalize_key(seq_pri)
        seq_sec = HotkeyManager._normalize_key(seq_sec)
        if seq_sec and seq_sec.lower() == seq_pri.lower():
            seq_sec = ""
            
        return cmd, seq_pri, seq_sec