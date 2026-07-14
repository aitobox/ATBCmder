from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QTableWidget,
    QTableWidgetItem, QPushButton, QDialog, QFormLayout, QKeySequenceEdit,
    QLabel, QHeaderView, QDialogButtonBox, QLineEdit, QMessageBox
)
from PySide6.QtGui import QKeySequence
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.core.config import Config, _DEFAULTS
from atbcmder.core.i18n import tr


def _cmd_desc(cmd: str) -> str:
    """Return a translated tooltip description for *cmd*."""
    _DESC = {
        # File operations
        "cm_View": tr("View file"),
        "cm_Edit": tr("Edit file"),
        "cm_Copy": tr("Copy selected files"),
        "cm_Move": tr("Move selected files"),
        "cm_Rename": tr("Rename selected file"),
        "cm_Delete": tr("Delete selected files"),
        "cm_MkDir": tr("Create directory"),
        "cm_SymLink": tr("Create symbolic link"),
        "cm_HardLink": tr("Create hard link"),
        "cm_Wipe": tr("Securely delete (wipe)"),
        "cm_PackFiles": tr("Pack files into archive"),
        "cm_ExtractFiles": tr("Extract files from archive"),
        "cm_Split": tr("Split file"),
        "cm_Combine": tr("Combine split files"),
        "cm_MultiRename": tr("Multi-rename tool"),
        "cm_CalculateChecksum": tr("Calculate checksum"),
        "cm_VerifyChecksum": tr("Verify checksum"),
        "cm_SetFileProperties": tr("Properties / attributes"),
        "cm_SetFileDate": tr("Set file date/time"),
        "cm_CompareByContent": tr("Compare by content"),
        "cm_SyncDirs": tr("Synchronize directories"),
        # Navigation
        "cm_Open": tr("Open file/folder"),
        "cm_GoToParent": tr("Go to parent directory"),
        "cm_GoToRoot": tr("Go to root directory"),
        "cm_GoToHome": tr("Go to home directory"),
        "cm_GoToFirst": tr("Go to first file"),
        "cm_GoToLast": tr("Go to last file"),
        "cm_GoToNext": tr("Go to next file"),
        "cm_GoToPrev": tr("Go to previous file"),
        "cm_GoToUp": tr("Navigate up"),
        "cm_GoToNextDrive": tr("Go to next drive"),
        "cm_GoToPrevDrive": tr("Go to previous drive"),
        "cm_DirHistory": tr("Show directory history"),
        "cm_DirHotList": tr("Show directory hotlist"),
        "cm_AddDirToHotlist": tr("Add current dir to hotlist"),
        "cm_ChangeDir": tr("Change directory"),
        "cm_ChangeDirToParent": tr("Change to parent"),
        "cm_ChangeDirToHome": tr("Change to home directory"),
        "cm_ChangeDirToRoot": tr("Change to root"),
        "cm_Drives": tr("Show drive list"),
        "cm_OpenDrive": tr("Open drive"),
        "cm_Exchange": tr("Exchange left/right panels"),
        "cm_TargetEqualSource": tr("Target = source directory"),
        "cm_SyncSlaveDir": tr("Sync target dir with source"),
        "cm_FocusCmdLine": tr("Focus command line"),
        "cm_FocusSwap": tr("Swap focus between panels"),
        "cm_OpenPathFromHistory": tr("Open path from history"),
        # Mark / Selection
        "cm_SelectAll": tr("Select all"),
        "cm_DeselectAll": tr("Deselect all"),
        "cm_MarkInvert": tr("Invert selection"),
        "cm_MarkPlus": tr("Mark group"),
        "cm_MarkMinus": tr("Unmark group"),
        "cm_MarkCurrentExt": tr("Mark all with same extension"),
        "cm_UnmarkCurrentExt": tr("Unmark all with same extension"),
        "cm_MarkCurrentName": tr("Mark all with same name"),
        "cm_UnmarkCurrentName": tr("Unmark all with same name"),
        "cm_MarkGroup": tr("Mark group by pattern"),
        "cm_UnmarkGroup": tr("Unmark group by pattern"),
        "cm_MarkAll": tr("Mark all files"),
        "cm_UnmarkAll": tr("Unmark all files"),
        "cm_MarkMarkAll": tr("Toggle mark all"),
        "cm_ClearAll": tr("Clear all marks"),
        "cm_MarkByAttr": tr("Mark by attributes"),
        "cm_MarkByContent": tr("Mark by content"),
        "cm_MarkByDate": tr("Mark by date"),
        "cm_MarkBySize": tr("Mark by size"),
        "cm_CopyNamesToClip": tr("Copy names to clipboard"),
        "cm_CopyFullNamesToClip": tr("Copy full names to clipboard"),
        "cm_CopyFileNameToClip": tr("Copy filename to clipboard"),
        "cm_CopyFullFilePathToClip": tr("Copy full file path to clipboard"),
        "cm_MarkCopyNames": tr("Copy marked names"),
        # Sort
        "cm_SortByName": tr("Sort by name"),
        "cm_SortByExt": tr("Sort by extension"),
        "cm_SortBySize": tr("Sort by size"),
        "cm_SortByDate": tr("Sort by date"),
        "cm_SortByAttr": tr("Sort by attributes"),
        "cm_SortByContent": tr("Sort by content"),
        "cm_SortDescending": tr("Sort descending"),
        "cm_SortFolderFirst": tr("Folders first"),
        "cm_SortCaseSensitive": tr("Toggle case-sensitive sort"),
        "cm_SortNone": tr("No sorting"),
        "cm_SortReverse": tr("Reverse sort order"),
        # View modes
        "cm_ListView": tr("List view"),
        "cm_BriefView": tr("Brief view"),
        "cm_ColumnsView": tr("Columns view"),
        "cm_ThumbnailsView": tr("Thumbnails view"),
        "cm_TreeView": tr("Tree view"),
        "cm_QuickView": tr("Quick view (preview)"),
        # UI toggles
        "cm_ShowHiddenFiles": tr("Toggle hidden files"),
        "cm_ShowMenuBar": tr("Toggle menu bar"),
        "cm_ShowToolBar": tr("Toggle toolbar"),
        "cm_ShowButtons": tr("Toggle buttons"),
        "cm_ShowStatusBar": tr("Toggle status bar"),
        "cm_ShowTabs": tr("Toggle tabs bar"),
        "cm_ShowCommandLine": tr("Toggle command line"),
        "cm_ShowDirTree": tr("Toggle directory tree"),
        "cm_ShowDriveButtons": tr("Toggle drive buttons"),
        "cm_ShowQuickFilter": tr("Toggle quick filter panel"),
        "cm_FullScreen": tr("Toggle full screen"),
        "cm_MaximizePanel": tr("Maximize panel"),
        "cm_MaximizeWindow": tr("Maximize window"),
        "cm_MinimizeWindow": tr("Minimize window"),
        "cm_RestoreWindow": tr("Restore window"),
        # Tabs
        "cm_NewTab": tr("New tab"),
        "cm_CloseTab": tr("Close tab"),
        "cm_CloseAllTabs": tr("Close all tabs"),
        "cm_CloseOtherTabs": tr("Close other tabs"),
        "cm_NextTab": tr("Next tab"),
        "cm_PrevTab": tr("Previous tab"),
        "cm_MoveTabLeft": tr("Move tab to left"),
        "cm_MoveTabRight": tr("Move tab to right"),
        "cm_SaveTab": tr("Save tab"),
        "cm_LoadTab": tr("Load saved tab"),
        "cm_CopyTabToOtherPanel": tr("Copy tab to other panel"),
        "cm_MoveTabToOtherPanel": tr("Move tab to other panel"),
        # Search & filter
        "cm_FileSearch": tr("Search for files"),
        "cm_SearchInFiles": tr("Search in files"),
        "cm_QuickSearch": tr("Quick search"),
        "cm_QuickFilter": tr("Quick filter"),
        # Config
        "cm_Options": tr("Configuration / options"),
        "cm_OptionsHotKeys": tr("Hotkey configuration"),
        "cm_OptionsToolbar": tr("Toolbar customization"),
        "cm_OptionsColors": tr("Colors configuration"),
        "cm_OptionsFonts": tr("Fonts configuration"),
        "cm_OptionsLanguage": tr("Language selection"),
        "cm_OptionsLayout": tr("Layout configuration"),
        "cm_OptionsPlugins": tr("Plugins configuration"),
        "cm_OptionsEditor": tr("Editor configuration"),
        "cm_OptionsViewer": tr("Viewer configuration"),
        "cm_OptionsTerminal": tr("Terminal configuration"),
        "cm_OptionsIcons": tr("Icons configuration"),
        "cm_OptionsButtons": tr("Buttons bar configuration"),
        "cm_OptionsColumns": tr("Custom columns configuration"),
        "cm_OptionsFileAssociations": tr("File associations"),
        "cm_OptionsFileOperations": tr("File operations settings"),
        "cm_OptionsDirectoryHotlist": tr("Directory hotlist configuration"),
        "cm_OptionsFavorites": tr("Favorites configuration"),
        # Network
        "cm_FTPConnect": tr("Connect to FTP"),
        "cm_FTPDisconnect": tr("Disconnect FTP"),
        "cm_FTPQuickConnect": tr("Quick FTP connect"),
        "cm_SFTPConnect": tr("Connect via SFTP"),
        "cm_SFTPDisconnect": tr("Disconnect SFTP"),
        "cm_SambaConnect": tr("Connect to Samba share"),
        "cm_SambaDisconnect": tr("Disconnect Samba"),
        "cm_WebDAVConnect": tr("Connect to WebDAV"),
        "cm_WebDAVDisconnect": tr("Disconnect WebDAV"),
        "cm_GDriveConnect": tr("Connect to Google Drive"),
        "cm_GDriveDisconnect": tr("Disconnect Google Drive"),
        "cm_NetworkBrowser": tr("Browse network shares"),
        "cm_NetworkConnect": tr("Network connect (general)"),
        "cm_NetworkDisconnect": tr("Network disconnect (general)"),
        # Help
        "cm_HelpAbout": tr("About"),
        "cm_HelpContents": tr("Help contents"),
        "cm_HelpIndex": tr("Help index"),
        "cm_HelpKeyboard": tr("Keyboard shortcuts help"),
        "cm_About": tr("About ATBCmder"),
        "cm_Changelog": tr("Show changelog"),
        "cm_VisitHomepage": tr("Visit homepage"),
        "cm_CheckForUpdate": tr("Check for updates"),
        # Misc
        "cm_Exit": tr("Exit application"),
        "cm_Refresh": tr("Refresh panel"),
        "cm_CopyNoConfirm": tr("Copy without confirmation"),
        "cm_MoveNoConfirm": tr("Move without confirmation"),
        "cm_CopyFullPath": tr("Copy full path to clipboard"),
        "cm_QuickOptions": tr("Quick options"),
        "cm_ShowLog": tr("Show log window"),
        "cm_ShowSysInfo": tr("Show system info"),
        "cm_DiskBenchmark": tr("Disk benchmark"),
        "cm_OperationsLog": tr("Show operations log"),
        "cm_ToggleBetweenPanels": tr("Toggle between panels"),
    }
    return _DESC.get(cmd, cmd)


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
        layout.setSpacing(10)

        # Context selector
        ctx_layout = QHBoxLayout()
        self._ctx_label = QLabel()
        ctx_layout.addWidget(self._ctx_label)
        self.context_combo = QComboBox(self)
        # Context items are keys — left unwrapped.
        self.context_combo.addItems(["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"])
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
        self.table.setColumnCount(3)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.doubleClicked.connect(self._on_edit)
        table_layout.addWidget(self.table)

        # Action buttons
        btn_layout = QVBoxLayout()
        self.add_btn = QPushButton(self)
        self.add_btn.clicked.connect(self._on_add)

        self.edit_btn = QPushButton(self)
        self.edit_btn.clicked.connect(self._on_edit)

        self.remove_btn = QPushButton(self)
        self.remove_btn.clicked.connect(self._on_remove)

        self.reset_btn = QPushButton(self)
        self.reset_btn.clicked.connect(self._on_reset)

        btn_layout.addWidget(self.add_btn)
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
        self.table.setHorizontalHeaderLabels([tr("Shortcut"), tr("Command"), tr("Description")])
        self.add_btn.setText(tr("Add..."))
        self.edit_btn.setText(tr("Edit..."))
        self.remove_btn.setText(tr("Remove"))
        self.reset_btn.setText(tr("Reset Defaults"))
        # Refresh tooltips on visible rows
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 1)
            if item:
                item.setToolTip(_cmd_desc(item.text()))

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
            context = self.context_combo.itemText(index)
        else:
            context = index
        self.table.setRowCount(0)
        bindings = self._bindings.get(context, {})
        for row, (key, cmd) in enumerate(sorted(bindings.items())):
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(key))
            cmd_item = QTableWidgetItem(cmd)
            cmd_item.setToolTip(_cmd_desc(cmd))
            self.table.setItem(row, 1, cmd_item)
            desc_item = QTableWidgetItem(_cmd_desc(cmd))
            self.table.setItem(row, 2, desc_item)
        # Re-apply filter
        self._on_filter(self._filter_input.text())

    def _on_filter(self, text: str) -> None:
        """Show/hide rows matching *text* (case-insensitive substring)."""
        needle = text.lower()
        for row in range(self.table.rowCount()):
            if not needle:
                self.table.setRowHidden(row, False)
                continue
            shortcut = self.table.item(row, 0)
            cmd = self.table.item(row, 1)
            match = False
            if shortcut and needle in shortcut.text().lower():
                match = True
            if cmd and needle in cmd.text().lower():
                match = True
            # Also match tooltip (description)
            if cmd and needle in (cmd.toolTip() or "").lower():
                match = True
            desc = self.table.item(row, 2)
            if desc and needle in desc.text().lower():
                match = True
            self.table.setRowHidden(row, not match)

    def _on_add(self) -> None:
        ctx = self.context_combo.currentText()
        dlg = HotkeyEditDialog(ctx, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            key, cmd = dlg.get_data()
            if not key or not cmd:
                return

            # Check for conflict
            if key in self._bindings[ctx] and self._bindings[ctx][key] != cmd:
                existing_cmd = self._bindings[ctx][key]
                reply = QMessageBox.question(
                    self,
                    tr("Shortcut Conflict"),
                    tr("The shortcut '%s' is already assigned to '%s' in this context.\nDo you want to overwrite it?") % (key, existing_cmd),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

            self._bindings[ctx][key] = cmd
            self._on_context_changed(self.context_combo.currentIndex())

    def _on_edit(self) -> None:
        selected = self.table.selectedRanges()
        if not selected:
            return
        row = selected[0].topRow()
        key = self.table.item(row, 0).text()
        cmd = self.table.item(row, 1).text()

        ctx = self.context_combo.currentText()
        dlg = HotkeyEditDialog(ctx, key, cmd, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_key, new_cmd = dlg.get_data()
            if not new_key or not new_cmd:
                return

            # Check for conflict (only if changing key sequence)
            if key != new_key and new_key in self._bindings[ctx] and self._bindings[ctx][new_key] != new_cmd:
                existing_cmd = self._bindings[ctx][new_key]
                reply = QMessageBox.question(
                    self,
                    tr("Shortcut Conflict"),
                    tr("The shortcut '%s' is already assigned to '%s' in this context.\nDo you want to overwrite it?") % (new_key, existing_cmd),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

            # Remove old if changed
            if key != new_key:
                self._bindings[ctx].pop(key, None)
            self._bindings[ctx][new_key] = new_cmd
            self._on_context_changed(self.context_combo.currentIndex())

    def _on_remove(self) -> None:
        selected = self.table.selectedRanges()
        if not selected:
            return
        row = selected[0].topRow()
        key = self.table.item(row, 0).text()
        ctx = self.context_combo.currentText()
        self._bindings[ctx].pop(key, None)
        self._on_context_changed(self.context_combo.currentIndex())

    def _on_reset(self) -> None:
        # Reset current context's bindings to defaults
        import copy
        orig_hotkeys = copy.deepcopy(Config().get("hotkeys"))
        Config()._data["hotkeys"] = copy.deepcopy(_DEFAULTS.get("hotkeys", {}))
        self.mgr._reset_instance()
        temp_mgr = HotkeyManager()
        ctx = self.context_combo.currentText()
        self._bindings[ctx] = temp_mgr.all_bindings(ctx)
        Config()._data["hotkeys"] = orig_hotkeys
        self.mgr._reset_instance()
        self.mgr = HotkeyManager()
        self._on_context_changed(self.context_combo.currentIndex())

    def save_settings(self) -> None:
        # Write back local copy to Config and HotkeyManager
        for ctx, bindings in self._bindings.items():
            self.mgr._bindings[ctx] = dict(bindings)
            Config().set("hotkeys", ctx, dict(bindings))
        Config().save()

        # Try to find MainWindow to sync shortcuts
        parent = self.parent()
        while parent is not None:
            if hasattr(parent, "_sync_menu_shortcuts"):
                parent._sync_menu_shortcuts()
                break
            parent = parent.parent()


class HotkeyEditDialog(QDialog):
    def __init__(self, context: str, command: str, primary_key: str = "", secondary_key: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(350)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.primary_edit = QKeySequenceEdit(self)
        if primary_key:
            self.primary_edit.setKeySequence(QKeySequence(primary_key))
            
        self.secondary_edit = QKeySequenceEdit(self)
        if secondary_key:
            self.secondary_edit.setKeySequence(QKeySequence(secondary_key))

        from atbcmder.core.cmd_registry import get_registry
        reg = get_registry()
        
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

    def get_data(self) -> tuple[str, str, str]:
        cmd = self._raw_command
        seq_pri = self.primary_edit.keySequence().toString()
        seq_sec = self.secondary_edit.keySequence().toString()
        
        if seq_pri.startswith("Cmd+"):
            seq_pri = "Ctrl+" + seq_pri[4:]
        if seq_sec.startswith("Cmd+"):
            seq_sec = "Ctrl+" + seq_sec[4:]
            
        return cmd, seq_pri, seq_sec