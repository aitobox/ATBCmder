"""
Menu bar construction, menu shortcut sync, the favorites menu and open-with helpers.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox, QPlainTextEdit, QTextEdit

from ..core.i18n import ptr, tr, safe_tr
from .tooltip_registry import get_tooltip_data
from .main_window_support import CMD_ALIASES, _MACOS_AVAILABLE

if TYPE_CHECKING:
    # Runtime QMenu stays out of module scope: tests patch atbcmder.ui.main_window.QMenu.
    from PySide6.QtWidgets import QMenu, QMenuBar


def _disable_menu_role_heuristic(action: QAction) -> None:
    """Keep ``action`` out of the macOS app menu unless it was given an explicit role.

    Qt's default ``TextHeuristicRole`` moves any action whose English text starts with
    "config", "options", "settings", "about", "quit" or "exit" into the app menu. That
    turned "Configuration of Favorite Tabs" into the app-menu Preferences item, removed
    the "Configuration of ..." entries from their menus, and stops matching as soon as
    the labels are translated. Preferences, About and Quit set their roles explicitly.
    """
    if action.menuRole() == QAction.MenuRole.TextHeuristicRole:
        action.setMenuRole(QAction.MenuRole.NoRole)


class MenusMixin:
    """Menu bar construction, menu shortcut sync, the favorites menu and open-with helpers. Mixed into ``MainWindow``."""

    def _init_menu(self) -> None:
        """Rebuild the whole menu bar; each top-level menu comes from its own builder."""
        for old_act in getattr(self, "_owned_menu_actions", ()):
            try:
                old_act.deleteLater()
            except RuntimeError:
                pass
        for old_menu in getattr(self, "_owned_menu_menus", ()):
            try:
                old_menu.deleteLater()
            except RuntimeError:
                pass
        self._owned_menu_actions = []
        self._owned_menu_menus = []

        menubar = self.menuBar()

        self._cmd_actions = {}

        file_menu = self._build_file_menu(menubar)
        # The real Edit menu also receives the items macOS adds on its own
        # ("Start Dictation", "Emoji & Symbols"). It must be built before Mark,
        # which shares its Select All action.
        edit_menu = self._build_edit_menu(menubar)
        mark_menu = self._build_mark_menu(menubar)
        commands_menu = self._build_commands_menu(menubar)
        show_menu = self._build_show_menu(menubar)
        network_menu = self._build_network_menu(menubar)
        tabs_menu = self._build_tabs_menu(menubar)
        self._fav_menu = self._build_fav_menu(menubar)
        self.tools_menu = self._build_tools_menu(menubar)
        config_menu = self._build_config_menu(menubar)
        help_menu = self._build_help_menu(menubar)

        # Sync all menu shortcuts
        self._sync_menu_shortcuts()

        # Listen for hotkey changes (only connect once to prevent duplicate subscriptions on retranslate_ui)
        if not getattr(self, "_hotkeys_connected", False):
            from atbcmder.core.hotkeys import HotkeySignals
            HotkeySignals().hotkeys_changed.connect(self._on_hotkeys_changed)
            self._hotkeys_connected = True

        # Enable tooltips on all top-level menus and submenus
        all_menus = [
            file_menu,
            edit_menu,
            mark_menu,
            commands_menu,
            show_menu,
            network_menu,
            self._saved_connections_menu,
            tabs_menu,
            self._fav_menu,
            self.tools_menu,
            config_menu,
            help_menu,
        ]
        for m in all_menus:
            if m:
                m.setToolTipsVisible(True)

        # Reparent QActions to their owning QMenu so retranslate_ui() never
        # leaves ~90 orphaned QActions attached directly to MainWindow.
        from PySide6.QtWidgets import QMenu

        seen_menus: set[int] = set()

        def _collect_menu_tree(menu_obj: QMenu) -> None:
            mid = id(menu_obj)
            if mid in seen_menus:
                return
            seen_menus.add(mid)
            self._owned_menu_menus.append(menu_obj)
            for act in menu_obj.actions():
                if act.parent() is self:
                    act.setParent(menu_obj)
                _disable_menu_role_heuristic(act)
                self._owned_menu_actions.append(act)
                sub = act.menu()
                if sub is not None:
                    _collect_menu_tree(sub)

        for child_menu in menubar.findChildren(QMenu):
            if child_menu.parent() is menubar:
                _collect_menu_tree(child_menu)

    def _add_cmd_action(self, cmd_id: str, action: QAction) -> None:
        """Register a menu action for ``cmd_id`` so hotkey sync and checked-state sync reach it."""
        self._cmd_actions.setdefault(cmd_id, []).append(action)
        tip_data = get_tooltip_data(cmd_id)
        if tip_data:
            action.setToolTip(f"{tip_data.title}\n{tip_data.description}")
            action.setStatusTip(tip_data.description)
        else:
            from ..core.cmd_registry import get_registry
            info = get_registry().get_info(cmd_id)
            if info and info.description:
                action.setToolTip(tr(info.description))  # i18n: dynamic
                action.setStatusTip(tr(info.description))  # i18n: dynamic

    def _build_file_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level File menu."""
        # 1. File Menu
        file_menu = menubar.addMenu(tr("File"))

        act_view = QAction(ptr("action", "View"), self)
        act_view.triggered.connect(self.cmd_View)
        file_menu.addAction(act_view)
        self._add_cmd_action("cm_View", act_view)

        act_edit = QAction(tr("Edit"), self)
        act_edit.triggered.connect(self.cmd_Edit)
        file_menu.addAction(act_edit)
        self._add_cmd_action("cm_Edit", act_edit)

        act_copy = QAction(tr("Copy"), self)
        act_copy.triggered.connect(self.cmd_Copy)
        file_menu.addAction(act_copy)
        self._add_cmd_action("cm_Copy", act_copy)

        act_move = QAction(tr("Move"), self)
        act_move.triggered.connect(self.cmd_Move)
        file_menu.addAction(act_move)
        self._add_cmd_action("cm_Move", act_move)

        act_mkdir = QAction(tr("Create Directory"), self)
        act_mkdir.triggered.connect(self.cmd_MakeDir)
        file_menu.addAction(act_mkdir)
        self._add_cmd_action("cm_MkDir", act_mkdir)
        self._cmd_actions.setdefault("cm_MakeDir", []).append(act_mkdir)

        act_delete = QAction(tr("Delete"), self)
        act_delete.triggered.connect(self.cmd_Delete)
        file_menu.addAction(act_delete)
        self._add_cmd_action("cm_Delete", act_delete)

        # Rename shortcuts
        act_rename = QAction(tr("Rename"), self)
        act_rename.triggered.connect(self.cmd_RenameOnly)
        file_menu.addAction(act_rename)
        self._add_cmd_action("cm_RenameOnly", act_rename)

        file_menu.addSeparator()

        # Symlink / Hardlink
        act_symlink = QAction(tr("Create Symbolic &Link..."), self)
        act_symlink.triggered.connect(self.cmd_SymLink)
        file_menu.addAction(act_symlink)
        self._add_cmd_action("cm_SymLink", act_symlink)

        act_hardlink = QAction(tr("Create &Hard Link..."), self)
        act_hardlink.triggered.connect(self.cmd_HardLink)
        file_menu.addAction(act_hardlink)
        self._add_cmd_action("cm_HardLink", act_hardlink)
        file_menu.addSeparator()

        act_setprops = QAction(tr("Change &Attributes..."), self)
        act_setprops.triggered.connect(self.cmd_SetFileProperties)
        file_menu.addAction(act_setprops)
        self._add_cmd_action("cm_SetFileProperties", act_setprops)

        act_fileprops = QAction(tr("Show &File Properties"), self)
        act_fileprops.triggered.connect(self.cmd_FileProperties)
        file_menu.addAction(act_fileprops)
        self._add_cmd_action("cm_FileProperties", act_fileprops)

        act_calc_space = QAction(tr("Calculate &Occupied Space"), self)
        act_calc_space.triggered.connect(self.cmd_CalculateSpace)
        file_menu.addAction(act_calc_space)
        self._add_cmd_action("cm_CalculateSpace", act_calc_space)

        act_cmp = QAction(tr("Compare by &Contents"), self)
        act_cmp.triggered.connect(self.cmd_CompareContents)
        file_menu.addAction(act_cmp)
        self._add_cmd_action("cm_CompareContents", act_cmp)

        act_multi = QAction(tr("Multi-&Rename Tool"), self)
        act_multi.triggered.connect(self.cmd_MultiRename)
        file_menu.addAction(act_multi)
        self._add_cmd_action("cm_MultiRename", act_multi)
        file_menu.addSeparator()

        # Archiving
        act_pack = QAction(tr("&Pack Files..."), self)
        act_pack.triggered.connect(self.cmd_Pack)
        file_menu.addAction(act_pack)
        self._add_cmd_action("cm_PackFiles", act_pack)

        act_extract = QAction(tr("&Extract Files..."), self)
        act_extract.triggered.connect(self.cmd_Extract)
        file_menu.addAction(act_extract)
        self._add_cmd_action("cm_ExtractFiles", act_extract)

        act_split = QAction(tr("Spl&it File..."), self)
        act_split.triggered.connect(self.cmd_FileSpliter)
        file_menu.addAction(act_split)
        self._add_cmd_action("cm_FileSpliter", act_split)

        act_combine = QAction(tr("Com&bine Files..."), self)
        act_combine.triggered.connect(self.cmd_FileLinker)
        file_menu.addAction(act_combine)
        self._add_cmd_action("cm_FileLinker", act_combine)

        act_chk_calc = QAction(tr("Calculate Check&sum..."), self)
        act_chk_calc.triggered.connect(self.cmd_ChecksumCalc)
        file_menu.addAction(act_chk_calc)
        self._add_cmd_action("cm_CalculateChecksum", act_chk_calc)
        self._cmd_actions.setdefault("cm_CheckSumCalc", []).append(act_chk_calc)

        act_chk_verify = QAction(tr("&Verify Checksum..."), self)
        act_chk_verify.triggered.connect(self.cmd_ChecksumVerify)
        file_menu.addAction(act_chk_verify)
        self._add_cmd_action("cm_VerifyChecksum", act_chk_verify)
        self._cmd_actions.setdefault("cm_CheckSumVerify", []).append(act_chk_verify)

        file_menu.addSeparator()

        # Wipe (Secure Delete)
        act_wipe = QAction(tr("Secure Delete (Wipe)..."), self)
        act_wipe.triggered.connect(self.cmd_Wipe)
        file_menu.addAction(act_wipe)
        self._add_cmd_action("cm_Wipe", act_wipe)

        file_menu.addSeparator()

        act_exit = QAction(tr("Exit"), self)
        act_exit.setMenuRole(QAction.MenuRole.QuitRole)
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)
        self._add_cmd_action("cm_Exit", act_exit)
        return file_menu

    def _build_edit_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the standard macOS Edit menu.

        Each item acts on the focused text field when there is one (path bar, command
        line, inline rename, viewers) and otherwise runs the file command that owns
        the shortcut. Undo, Cut, Copy and Paste are only enabled where they have such a
        target (see ``_update_edit_menu_state``). Double Commander's cm_EditUndo/cm_EditCut/cm_EditCopy/
        cm_EditPaste/cm_EditRedo are internal-editor commands (feditor.pas), so they
        stay editor stubs instead of becoming aliases of these.
        """
        edit_menu = menubar.addMenu(tr("Edit"))

        self._act_edit_undo = QAction(tr("&Undo"), self)
        self._act_edit_undo.setShortcut(QKeySequence("Ctrl+Z"))  # Cmd+Z; text fields claim it first
        self._act_edit_undo.triggered.connect(lambda: self._edit_in_focused_text("undo", None))
        edit_menu.addAction(self._act_edit_undo)
        edit_menu.addSeparator()

        self._act_edit_cut = act_cut = QAction(tr("Cu&t"), self)
        act_cut.triggered.connect(lambda: self._edit_in_focused_text("cut", self.cmd_CutToClipboard))
        edit_menu.addAction(act_cut)
        self._add_cmd_action("cm_CutToClipboard", act_cut)

        self._act_edit_copy = act_copy = QAction(tr("&Copy"), self)
        act_copy.triggered.connect(lambda: self._edit_in_focused_text("copy", self.cmd_CopyToClipboard))
        edit_menu.addAction(act_copy)
        self._add_cmd_action("cm_CopyToClipboard", act_copy)

        self._act_edit_paste = act_paste = QAction(tr("&Paste"), self)
        act_paste.triggered.connect(lambda: self._edit_in_focused_text("paste", self.cmd_PasteFromClipboard))
        edit_menu.addAction(act_paste)
        self._add_cmd_action("cm_PasteFromClipboard", act_paste)
        edit_menu.addSeparator()

        self._act_select_all = QAction(tr("Select All"), self)
        self._act_select_all.triggered.connect(
            lambda: self._edit_in_focused_text("selectAll", self._select_all_in_active_panel)
        )
        edit_menu.addAction(self._act_select_all)
        self._add_cmd_action("cm_MarkMarkAll", self._act_select_all)

        edit_menu.aboutToShow.connect(self._update_edit_menu_state)
        if not getattr(self, "_edit_focus_connected", False):
            QApplication.instance().focusChanged.connect(self._update_edit_menu_state)
            self._edit_focus_connected = True
        self._update_edit_menu_state()
        return edit_menu

    @staticmethod
    def _focused_text_widget() -> QLineEdit | QTextEdit | QPlainTextEdit | None:
        widget = QApplication.focusWidget()
        if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit)):
            return widget
        return None

    def _edit_in_focused_text(self, op: str, fallback: Callable[[], object] | None) -> None:
        """Run ``op`` (undo/cut/copy/paste/selectAll) on the focused text field, else ``fallback``.

        Read-only text only takes copy and select all, matching which shortcuts Qt's
        text widgets claim.
        """
        widget = self._focused_text_widget()
        if widget is not None and (op in ("copy", "selectAll") or not widget.isReadOnly()):
            getattr(widget, op)()
            return
        if fallback is not None:
            fallback()

    def _select_all_in_active_panel(self) -> None:
        panel = self.active_panel
        model = panel.current_model() if panel is not None else None
        if model is not None:
            model.select_all()

    def _focus_in_file_list(self) -> bool:
        focus = QApplication.focusWidget()
        if focus is None:
            return False
        for name in ("left_panel", "right_panel"):
            panel = getattr(self, name, None)
            view = panel.current_view() if panel is not None else None
            if view is not None and (focus is view or view.isAncestorOf(focus)):
                return True
        return False

    def _update_edit_menu_state(self, *_focus_change: object) -> None:
        """Enable Undo/Cut/Copy/Paste only where they have a target.

        On macOS an enabled menu item fires on its key equivalent before the focused
        widget sees the key, unless that widget claims it (as text fields do). Disabled
        elsewhere, Cmd+C/X/V/Z keep reaching Quick View tables, the image editor and
        other windows exactly as before the Edit menu existed. Runs on every focus
        change and when the menu opens; Select All keeps its long-standing window-wide
        Cmd+A.
        """
        try:
            text = self._focused_text_widget()
            editable = text is not None and not text.isReadOnly()
            in_file_list = text is None and self._focus_in_file_list()
            self._act_edit_undo.setEnabled(editable)
            self._act_edit_cut.setEnabled(editable or in_file_list)
            self._act_edit_copy.setEnabled(text is not None or in_file_list)
            self._act_edit_paste.setEnabled(editable or in_file_list)
        except RuntimeError:
            pass  # actions deleted by a menu rebuild in progress

    def _build_mark_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Mark menu."""
        # 2. Mark / Selection Menu
        mark_menu = menubar.addMenu(tr("Mark"))

        mark_menu.addAction(self._act_select_all)  # shared with the Edit menu

        act_desel_all = QAction(tr("Deselect All"), self)
        act_desel_all.triggered.connect(lambda: self.active_panel and self.active_panel.current_model() and self.active_panel.current_model().deselect_all())
        mark_menu.addAction(act_desel_all)
        self._add_cmd_action("cm_MarkUnmarkAll", act_desel_all)

        act_invert = QAction(tr("Invert Selection"), self)
        act_invert.triggered.connect(lambda: self.active_panel and self.active_panel.current_model() and self.active_panel.current_model().invert_selection())
        mark_menu.addAction(act_invert)
        self._add_cmd_action("cm_MarkInvert", act_invert)

        mark_menu.addSeparator()

        act_mark_plus = QAction(tr("Select Group (Wildcard)..."), self)
        act_mark_plus.triggered.connect(self.cmd_MarkPlus)
        mark_menu.addAction(act_mark_plus)
        self._add_cmd_action("cm_MarkPlus", act_mark_plus)

        act_mark_minus = QAction(tr("Deselect Group (Wildcard)..."), self)
        act_mark_minus.triggered.connect(self.cmd_MarkMinus)
        mark_menu.addAction(act_mark_minus)
        self._add_cmd_action("cm_MarkMinus", act_mark_minus)

        mark_menu.addSeparator()

        act_mark_ext = QAction(tr("Select Matching Extension"), self)
        act_mark_ext.triggered.connect(self.cmd_MarkCurrentExtension)
        mark_menu.addAction(act_mark_ext)
        self._add_cmd_action("cm_MarkCurrentExtension", act_mark_ext)

        act_unmark_ext = QAction(tr("Deselect Matching Extension"), self)
        act_unmark_ext.triggered.connect(self.cmd_UnmarkCurrentExtension)
        mark_menu.addAction(act_unmark_ext)
        self._add_cmd_action("cm_UnmarkCurrentExtension", act_unmark_ext)

        mark_menu.addSeparator()

        # Save/Restore selection
        act_save_sel = QAction(tr("Save Selection"), self)
        act_save_sel.triggered.connect(self.cmd_SaveSelection)
        mark_menu.addAction(act_save_sel)
        self._add_cmd_action("cm_SaveSelection", act_save_sel)

        act_rest_sel = QAction(tr("Restore Selection"), self)
        act_rest_sel.triggered.connect(self.cmd_RestoreSelection)
        mark_menu.addAction(act_rest_sel)
        self._add_cmd_action("cm_RestoreSelection", act_rest_sel)

        act_save_sel_file = QAction(tr("Save Selection to File..."), self)
        act_save_sel_file.triggered.connect(self.cmd_SaveSelectionToFile)
        mark_menu.addAction(act_save_sel_file)
        self._add_cmd_action("cm_SaveSelectionToFile", act_save_sel_file)

        act_load_sel_file = QAction(tr("Load Selection from File..."), self)
        act_load_sel_file.triggered.connect(self.cmd_LoadSelectionFromFile)
        mark_menu.addAction(act_load_sel_file)
        self._add_cmd_action("cm_LoadSelectionFromFile", act_load_sel_file)

        act_load_sel_clip = QAction(tr("Load Selection from Clipboard"), self)
        act_load_sel_clip.triggered.connect(self.cmd_LoadSelectionFromClip)
        mark_menu.addAction(act_load_sel_clip)
        self._add_cmd_action("cm_LoadSelectionFromClip", act_load_sel_clip)

        mark_menu.addSeparator()

        # Copy names to clipboard
        act_copy_names = QAction(tr("Copy Filenames to Clipboard"), self)
        act_copy_names.triggered.connect(self.cmd_CopyNamesToClip)
        mark_menu.addAction(act_copy_names)
        self._add_cmd_action("cm_CopyNamesToClip", act_copy_names)

        act_copy_paths = QAction(tr("Copy Full Paths to Clipboard"), self)
        act_copy_paths.triggered.connect(self.cmd_CopyFullNamesToClip)
        mark_menu.addAction(act_copy_paths)
        self._add_cmd_action("cm_CopyFullNamesToClip", act_copy_paths)

        act_copy_details = QAction(tr("Copy all shown &columns"), self)
        act_copy_details.triggered.connect(self.cmd_CopyFileDetailsToClip)
        mark_menu.addAction(act_copy_details)
        self._add_cmd_action("cm_CopyFileDetailsToClip", act_copy_details)
        mark_menu.addSeparator()

        act_mark_name = QAction(tr("Select All with Same &Name"), self)
        act_mark_name.triggered.connect(self.cmd_MarkCurrentName)
        mark_menu.addAction(act_mark_name)
        self._add_cmd_action("cm_MarkCurrentName", act_mark_name)

        act_mark_name_ext = QAction(tr("Select All with Same Name and E&xtension"), self)
        act_mark_name_ext.triggered.connect(self.cmd_MarkCurrentNameExt)
        mark_menu.addAction(act_mark_name_ext)
        self._add_cmd_action("cm_MarkCurrentNameExt", act_mark_name_ext)

        act_unmark_name = QAction(tr("Unselect All with Same &Name"), self)
        act_unmark_name.triggered.connect(self.cmd_UnmarkCurrentName)
        mark_menu.addAction(act_unmark_name)
        self._add_cmd_action("cm_UnmarkCurrentName", act_unmark_name)

        act_unmark_name_ext = QAction(tr("Unselect All with Same Name and E&xtension"), self)
        act_unmark_name_ext.triggered.connect(self.cmd_UnmarkCurrentNameExt)
        mark_menu.addAction(act_unmark_name_ext)
        self._add_cmd_action("cm_UnmarkCurrentNameExt", act_unmark_name_ext)
        mark_menu.addSeparator()

        act_compare_dirs = QAction(tr("Compare Directories"), self)
        act_compare_dirs.triggered.connect(self.cmd_CompareDirectories)
        mark_menu.addAction(act_compare_dirs)
        self._add_cmd_action("cm_CompareDirectories", act_compare_dirs)
        return mark_menu

    def _build_commands_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Commands menu."""
        # 3. Commands Menu (Advanced tools)
        commands_menu = menubar.addMenu(tr("Commands"))

        act_search = QAction(tr("&Search..."), self)
        act_search.triggered.connect(self.cmd_Search)
        commands_menu.addAction(act_search)
        self._add_cmd_action("cm_Search", act_search)
        self._cmd_actions.setdefault("cm_FileSearch", []).append(act_search)

        act_hotlist = QAction(tr("Directory &Hotlist"), self)
        act_hotlist.triggered.connect(self.cmd_DirHotList)
        commands_menu.addAction(act_hotlist)
        self._add_cmd_action("cm_DirHotList", act_hotlist)

        act_quick_search = QAction(tr("&Quick Search"), self)
        act_quick_search.triggered.connect(self.cmd_QuickSearch)
        commands_menu.addAction(act_quick_search)
        self._add_cmd_action("cm_QuickSearch", act_quick_search)

        act_edit_path = QAction(tr("Enter Full Path and Go"), self)
        act_edit_path.triggered.connect(lambda: self.execute_command("cm_EditPath"))
        commands_menu.addAction(act_edit_path)
        self._add_cmd_action("cm_EditPath", act_edit_path)

        act_parent = QAction(tr("Go to Parent Directory"), self)
        act_parent.triggered.connect(lambda: self.execute_command("cm_ChangeDirToParent"))
        commands_menu.addAction(act_parent)
        self._add_cmd_action("cm_ChangeDirToParent", act_parent)

        act_root = QAction(tr("Go to Root Directory"), self)
        act_root.triggered.connect(lambda: self.execute_command("cm_ChangeDirToRoot"))
        commands_menu.addAction(act_root)
        self._add_cmd_action("cm_ChangeDirToRoot", act_root)

        act_history = QAction(tr("Show Directory History"), self)
        act_history.triggered.connect(lambda: self.execute_command("cm_DirHistory"))
        commands_menu.addAction(act_history)
        self._add_cmd_action("cm_DirHistory", act_history)

        act_history_prev = QAction(tr("History Back"), self)
        act_history_prev.triggered.connect(lambda: self.execute_command("cm_ViewHistoryPrev"))
        commands_menu.addAction(act_history_prev)
        self._add_cmd_action("cm_ViewHistoryPrev", act_history_prev)

        act_history_next = QAction(tr("History Forward"), self)
        act_history_next.triggered.connect(lambda: self.execute_command("cm_ViewHistoryNext"))
        commands_menu.addAction(act_history_next)
        self._add_cmd_action("cm_ViewHistoryNext", act_history_next)

        act_sync = QAction(tr("Syn&chronize dirs..."), self)
        act_sync.triggered.connect(self.cmd_SyncDirs)
        commands_menu.addAction(act_sync)
        self._add_cmd_action("cm_SyncDirs", act_sync)
        commands_menu.addSeparator()

        act_runterm = QAction(tr("Run &Terminal"), self)
        act_runterm.triggered.connect(self.cmd_RunTerm)
        commands_menu.addAction(act_runterm)
        self._add_cmd_action("cm_RunTerm", act_runterm)
        commands_menu.addSeparator()

        act_exchange = QAction(tr("Swap &Panels"), self)
        act_exchange.triggered.connect(self.cmd_Exchange)
        commands_menu.addAction(act_exchange)
        self._add_cmd_action("cm_Exchange", act_exchange)

        act_target_eq = QAction(tr("Target &= Source"), self)
        act_target_eq.triggered.connect(self.cmd_TargetEqualSource)
        commands_menu.addAction(act_target_eq)
        self._add_cmd_action("cm_TargetEqualSource", act_target_eq)
        commands_menu.addSeparator()

        act_count_dir = QAction(tr("Sho&w Occupied Space"), self)
        act_count_dir.triggered.connect(self.cmd_CountDirContent)
        commands_menu.addAction(act_count_dir)
        self._add_cmd_action("cm_CountDirContent", act_count_dir)
        commands_menu.addSeparator()

        # One QAction serves both the Commands and Show menus: two actions with
        # the same shortcut would make Qt treat Ctrl+B as ambiguous and fire neither.
        self._act_flat_view = QAction(tr("&Flat view"), self, checkable=True)
        self._act_flat_view.triggered.connect(self.cmd_FlatView)
        commands_menu.addAction(self._act_flat_view)
        self._add_cmd_action("cm_FlatView", self._act_flat_view)
        commands_menu.addSeparator()

        act_props = QAction(tr("File Properties / Attributes"), self)
        act_props.triggered.connect(self.cmd_Properties)
        commands_menu.addAction(act_props)
        self._add_cmd_action("cm_Properties", act_props)

        # macOS Spotlight search (only shown / functional on macOS)
        import sys as _sys
        if _sys.platform == "darwin" and _MACOS_AVAILABLE:
            commands_menu.addSeparator()
            act_spotlight = QAction(tr("Spotlight Search..."), self)
            act_spotlight.setShortcut(QKeySequence("Ctrl+Shift+F"))
            act_spotlight.triggered.connect(self.cmd_SpotlightSearch)
            commands_menu.addAction(act_spotlight)
        return commands_menu

    def _build_show_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Show menu."""
        # 4. Show Menu
        show_menu = menubar.addMenu(tr("Show"))
        self.show_menu = show_menu  # expose for TutorialEngine target resolution

        act_brief = QAction(tr("Brief view"), self, checkable=True)
        act_brief.triggered.connect(self.cmd_BriefView)
        show_menu.addAction(act_brief)
        self._add_cmd_action("cm_BriefView", act_brief)

        act_cols = QAction(tr("Full"), self, checkable=True)
        act_cols.triggered.connect(self.cmd_ColumnsView)
        show_menu.addAction(act_cols)
        self._add_cmd_action("cm_ColumnsView", act_cols)

        act_thumbs = QAction(tr("&Thumbnails view"), self, checkable=True)
        act_thumbs.triggered.connect(self.cmd_ThumbnailsView)
        show_menu.addAction(act_thumbs)
        self._add_cmd_action("cm_ThumbnailsView", act_thumbs)

        show_menu.addAction(self._act_flat_view)  # shared with the Commands menu

        act_quick = QAction(tr("&Quick View Panel"), self, checkable=True)
        # Meta is the Super key on Linux; Quick View takes Ctrl+Q there (see core.hotkeys).
        act_quick.setShortcut(QKeySequence("Ctrl+Q" if sys.platform.startswith("linux") else "Meta+Q"))
        act_quick.triggered.connect(self.cmd_QuickView)
        show_menu.addAction(act_quick)
        self._add_cmd_action("cm_QuickView", act_quick)
        self.act_quick = act_quick

        act_tree = QAction(tr("Tree View (Replace)"), self, checkable=True)
        act_tree.triggered.connect(self.cmd_TreeView)
        show_menu.addAction(act_tree)
        self._add_cmd_action("cm_TreeView", act_tree)

        act_tree_split = QAction(tr("Tree View (Split)"), self, checkable=True)
        act_tree_split.triggered.connect(self.cmd_TreeViewSplit)
        show_menu.addAction(act_tree_split)
        self._add_cmd_action("cm_TreeViewSplit", act_tree_split)

        act_tree_both = QAction(tr("Tree View (Both Panels)"), self, checkable=True)
        act_tree_both.triggered.connect(self.cmd_TreeViewBoth)
        show_menu.addAction(act_tree_both)
        self._add_cmd_action("cm_TreeViewBoth", act_tree_both)

        show_menu.addSeparator()

        act_show_hidden = QAction(tr("Show &Hidden/System Files"), self, checkable=True)
        act_show_hidden.setChecked(self._cfg.get("view", "show_hidden", default=False))
        act_show_hidden.triggered.connect(self._toggle_show_hidden)
        show_menu.addAction(act_show_hidden)
        self._add_cmd_action("cm_ShowHiddenFiles", act_show_hidden)
        self._cmd_actions.setdefault("cm_ShowSysFiles", []).append(act_show_hidden)

        act_show_toolbar = QAction(tr("Show/Hide &Toolbar"), self, checkable=True)
        act_show_toolbar.setChecked(self._cfg.get("ui", "toolbar_visible", default=True))
        act_show_toolbar.triggered.connect(self.cmd_VisButtonbar)
        show_menu.addAction(act_show_toolbar)
        self._add_cmd_action("cm_VisButtonbar", act_show_toolbar)

        self._act_show_status_widget = QAction(tr("Show System Status in Toolbar"), self, checkable=True)
        self._act_show_status_widget.setChecked(getattr(self, "_status_widget_visible", True))
        self._act_show_status_widget.triggered.connect(self.cmd_VisSystemStatus)
        show_menu.addAction(self._act_show_status_widget)
        self._add_cmd_action("cm_VisSystemStatus", self._act_show_status_widget)

        act_show_semantic = QAction(tr("Show/Hide Semantic Command"), self, checkable=True)
        act_show_semantic.setChecked(
            self._cfg.get("ui", "cmdline_visible", default=False)
        )
        act_show_semantic.triggered.connect(self.cmd_VisSemanticCommand)
        show_menu.addAction(act_show_semantic)
        self._add_cmd_action("cm_VisSemanticCommand", act_show_semantic)

        act_show_fkeys = QAction(tr("Show/Hide &Function Key Buttons"), self, checkable=True)
        act_show_fkeys.setChecked(
            self._cfg.get("ui", "function_keys_visible", default=True)
        )
        act_show_fkeys.triggered.connect(self.cmd_VisKeyButtons)
        show_menu.addAction(act_show_fkeys)
        self._add_cmd_action("cm_VisKeyButtons", act_show_fkeys)

        show_menu.addSeparator()
        act_all_files = QAction(tr("Show &All Files"), self)
        act_all_files.setToolTip(tr("Clear the file mask and quick filter so every file is listed again"))
        act_all_files.triggered.connect(self.cmd_SrcAllFiles)
        show_menu.addAction(act_all_files)
        self._add_cmd_action("cm_SrcAllFiles", act_all_files)

        act_custom_files = QAction(tr("Show &Custom Files..."), self)
        act_custom_files.setToolTip(tr("Show only files matching masks such as *.exe, *.xls, *.doc"))
        act_custom_files.triggered.connect(self.cmd_SrcUserDef)
        show_menu.addAction(act_custom_files)
        self._add_cmd_action("cm_SrcUserDef", act_custom_files)
        show_menu.addSeparator()

        act_refresh = QAction(tr("&Refresh"), self)
        act_refresh.triggered.connect(self.cmd_Refresh)
        show_menu.addAction(act_refresh)
        self._add_cmd_action("cm_Refresh", act_refresh)
        show_menu.addSeparator()

        act_sort_name = QAction(tr("Sort by &Name"), self, checkable=True)
        act_sort_name.triggered.connect(self.cmd_SortByName)
        show_menu.addAction(act_sort_name)
        self._add_cmd_action("cm_SortByName", act_sort_name)

        act_sort_ext = QAction(tr("Sort by &Extension"), self, checkable=True)
        act_sort_ext.triggered.connect(self.cmd_SortByExt)
        show_menu.addAction(act_sort_ext)
        self._add_cmd_action("cm_SortByExt", act_sort_ext)

        act_sort_size = QAction(tr("Sort by &Size"), self, checkable=True)
        act_sort_size.triggered.connect(self.cmd_SortBySize)
        show_menu.addAction(act_sort_size)
        self._add_cmd_action("cm_SortBySize", act_sort_size)

        act_sort_date = QAction(tr("Sort by &Date"), self, checkable=True)
        act_sort_date.triggered.connect(self.cmd_SortByDate)
        show_menu.addAction(act_sort_date)
        self._add_cmd_action("cm_SortByDate", act_sort_date)

        act_sort_attr = QAction(tr("Sort by &Attributes"), self, checkable=True)
        act_sort_attr.triggered.connect(self.cmd_SortByAttr)
        show_menu.addAction(act_sort_attr)
        self._add_cmd_action("cm_SortByAttr", act_sort_attr)
        show_menu.addSeparator()

        act_reverse = QAction(tr("Re&verse Order"), self, checkable=True)
        act_reverse.triggered.connect(self.cmd_ReverseOrder)
        show_menu.addAction(act_reverse)
        self._add_cmd_action("cm_ReverseOrder", act_reverse)
        show_menu.addSeparator()

        act_horiz = QAction(tr("&Horizontal Panels Mode"), self, checkable=True)
        act_horiz.setChecked(self._horizontal_mode)
        act_horiz.triggered.connect(self.cmd_HorizontalFilePanels)
        show_menu.addAction(act_horiz)
        self._add_cmd_action("cm_HorizontalFilePanels", act_horiz)
        self._add_cmd_action("cm_HorizontalPanels", act_horiz)
        self.act_horiz = act_horiz
        return show_menu

    def _build_network_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Network menu."""
        # 5. Network Menu
        network_menu = menubar.addMenu(tr("Network"))
        act_net_connect = QAction(tr("&Quick Connect..."), self)
        act_net_connect.setToolTip(tr("Connect without saving.\n\nEnter host details directly to establish a temporary connection."))
        act_net_connect.triggered.connect(self.cmd_NetworkConnect)
        network_menu.addAction(act_net_connect)
        self._add_cmd_action("cm_NetworkConnect", act_net_connect)

        act_manage_conn = QAction(tr("&Manage Connections..."), self)
        from atbcmder.platform.capabilities import feature_available
        if feature_available("smb_mount"):
            act_manage_conn.setToolTip(tr("Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections."))
        else:
            act_manage_conn.setToolTip(tr("Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/WebDAV connections."))
        act_manage_conn.triggered.connect(self.cmd_ManageConnections)
        network_menu.addAction(act_manage_conn)
        self._add_cmd_action("cm_ManageConnections", act_manage_conn)

        self.act_net_disconnect = QAction(tr("Network &Disconnect"), self)
        self.act_net_disconnect.triggered.connect(self.cmd_NetworkDisconnect)
        network_menu.addAction(self.act_net_disconnect)
        self._add_cmd_action("cm_NetworkDisconnect", self.act_net_disconnect)
        network_menu.aboutToShow.connect(self._update_network_menu_state)
        network_menu.addSeparator()

        # Saved Sessions submenu — rebuilt dynamically when opened
        self._saved_connections_menu = network_menu.addMenu(tr("&Saved Connections"))
        self._saved_connections_menu.aboutToShow.connect(self._rebuild_saved_connections_menu)
        self._rebuild_saved_connections_menu()  # initial build
        return network_menu

    def _build_tabs_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Tabs menu."""
        # 6. Tabs Menu
        tabs_menu = menubar.addMenu(tr("Tabs"))
        act_new_tab = QAction(tr("&New Tab"), self)
        act_new_tab.triggered.connect(self.cmd_NewTab)
        tabs_menu.addAction(act_new_tab)
        self._add_cmd_action("cm_NewTab", act_new_tab)

        act_rename_tab = QAction(tr("&Rename Tab"), self)
        act_rename_tab.triggered.connect(self.cmd_RenameTab)
        tabs_menu.addAction(act_rename_tab)
        self._add_cmd_action("cm_RenameTab", act_rename_tab)

        act_open_dir_tab = QAction(tr("Open &Folder in a New Tab"), self)
        act_open_dir_tab.triggered.connect(self.cmd_OpenDirInNewTab)
        tabs_menu.addAction(act_open_dir_tab)
        self._add_cmd_action("cm_OpenDirInNewTab", act_open_dir_tab)

        act_close_tab = QAction(tr("&Close Tab"), self)
        act_close_tab.triggered.connect(self.cmd_CloseTab)
        tabs_menu.addAction(act_close_tab)
        self._add_cmd_action("cm_CloseTab", act_close_tab)

        act_close_all = QAction(tr("Close &All Tabs"), self)
        act_close_all.triggered.connect(self.cmd_CloseAllTabs)
        tabs_menu.addAction(act_close_all)
        self._add_cmd_action("cm_CloseAllTabs", act_close_all)

        act_close_dup = QAction(tr("Close Duplicate Tabs"), self)
        act_close_dup.triggered.connect(self.cmd_CloseDuplicateTabs)
        tabs_menu.addAction(act_close_dup)
        self._add_cmd_action("cm_CloseDuplicateTabs", act_close_dup)
        tabs_menu.addSeparator()

        self.act_toggle_lock_tab = QAction(tr("Lock this tab"), self)
        self.act_toggle_lock_tab.triggered.connect(self.cmd_ToggleLockTab)
        tabs_menu.addAction(self.act_toggle_lock_tab)
        self._add_cmd_action("cm_ToggleLockTab", self.act_toggle_lock_tab)

        self.act_lock_tab_subdirs = QAction(tr("Locked, but directory changes allowed"), self)
        self.act_lock_tab_subdirs.setCheckable(True)
        self.act_lock_tab_subdirs.triggered.connect(self.cmd_SetTabOptionLockWithSubdirs)
        tabs_menu.addAction(self.act_lock_tab_subdirs)
        self._add_cmd_action("cm_SetTabOptionLockWithSubdirs", self.act_lock_tab_subdirs)

        tabs_menu.aboutToShow.connect(self._update_tabs_menu_state)
        tabs_menu.addSeparator()

        act_next_tab = QAction(tr("Switch to Nex&t Tab"), self)
        act_next_tab.triggered.connect(self.cmd_NextTab)
        tabs_menu.addAction(act_next_tab)
        self._add_cmd_action("cm_NextTab", act_next_tab)

        act_prev_tab = QAction(tr("Switch to &Previous Tab"), self)
        act_prev_tab.triggered.connect(self.cmd_PrevTab)
        tabs_menu.addAction(act_prev_tab)
        self._add_cmd_action("cm_PrevTab", act_prev_tab)
        tabs_menu.addSeparator()

        act_save_tabs = QAction(tr("&Save Tabs to File"), self)
        act_save_tabs.triggered.connect(self.cmd_SaveTabs)
        tabs_menu.addAction(act_save_tabs)
        self._add_cmd_action("cm_SaveTabs", act_save_tabs)

        act_load_tabs = QAction(tr("&Load Tabs from File"), self)
        act_load_tabs.triggered.connect(self.cmd_LoadTabs)
        tabs_menu.addAction(act_load_tabs)
        self._add_cmd_action("cm_LoadTabs", act_load_tabs)

        # Shared with the Favorites menu so Ctrl+Shift+D is owned by a single action.
        self._act_fav_save = QAction(tr("Save current tabs to a New Favorite Tabs"), self)
        self._act_fav_save.triggered.connect(self.cmd_SaveFavoriteTabs)
        tabs_menu.addAction(self._act_fav_save)
        self._add_cmd_action("cm_SaveFavoriteTabs", self._act_fav_save)

        act_load_fav = QAction(tr("Load tabs from Favorite Tabs"), self)
        act_load_fav.triggered.connect(self.cmd_LoadFavoriteTabs)
        tabs_menu.addAction(act_load_fav)
        self._add_cmd_action("cm_LoadFavoriteTabs", act_load_fav)

        act_copy_tabs = QAction(tr("&Copy All Tabs to Opposite Panel"), self)
        act_copy_tabs.triggered.connect(self.cmd_CopyAllTabsToOpposite)
        tabs_menu.addAction(act_copy_tabs)
        self._add_cmd_action("cm_CopyAllTabsToOpposite", act_copy_tabs)
        return tabs_menu

    def _build_fav_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Favorites menu."""
        # 7. Favorites Menu
        self._fav_menu = menubar.addMenu(tr("Favorites"))

        self._fav_menu.addAction(self._act_fav_save)  # shared with the Tabs menu

        self._act_fav_resave = QAction(tr("Resave on the last Favorite Tabs loaded"), self)
        self._act_fav_resave.triggered.connect(self.cmd_ResaveFavoriteTabs)
        self._fav_menu.addAction(self._act_fav_resave)
        self._add_cmd_action("cm_ResaveFavoriteTabs", self._act_fav_resave)

        self._act_fav_reload = QAction(tr("Reload the last Favorite Tabs loaded"), self)
        self._act_fav_reload.triggered.connect(self.cmd_ReloadFavoriteTabs)
        self._fav_menu.addAction(self._act_fav_reload)
        self._add_cmd_action("cm_ReloadFavoriteTabs", self._act_fav_reload)

        self._act_conf_favtabs = QAction(tr("Configuration of Favorite Tabs"), self)
        self._act_conf_favtabs.triggered.connect(self.cmd_ConfigFavoriteTabs)
        self._fav_menu.addAction(self._act_conf_favtabs)
        self._add_cmd_action("cm_ConfigFavoriteTabs", self._act_conf_favtabs)

        self._build_favorites_menu()
        return self._fav_menu

    def _build_tools_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Tools menu."""
        # 8. Tools Menu
        self.tools_menu = menubar.addMenu(tr("Tools"))
        act_system_status = QAction(tr("System Status..."), self)
        act_system_status.setShortcut(QKeySequence("Ctrl+Shift+M"))
        act_system_status.triggered.connect(self.cmd_SystemStatus)
        self.tools_menu.addAction(act_system_status)
        self._add_cmd_action("cm_SystemStatus", act_system_status)

        act_disk_analyze = QAction(tr("Disk Usage Analyzer..."), self)
        act_disk_analyze.triggered.connect(self.cmd_DiskUsageAnalyzer)
        self.tools_menu.addAction(act_disk_analyze)
        self._add_cmd_action("cm_DiskUsageAnalyzer", act_disk_analyze)

        act_disk_benchmark = QAction(tr("Disk Benchmark..."), self)
        act_disk_benchmark.triggered.connect(self.cmd_DiskBenchmark)
        self.tools_menu.addAction(act_disk_benchmark)
        self._add_cmd_action("cm_DiskBenchmark", act_disk_benchmark)

        act_recent_changes = QAction(tr("View Recently Modified Files/Folders..."), self)
        act_recent_changes.triggered.connect(self.cmd_RecentChanges)
        self.tools_menu.addAction(act_recent_changes)
        self._add_cmd_action("cm_RecentChanges", act_recent_changes)

        from atbcmder.platform.capabilities import feature_available
        if feature_available("system_clean"):
            act_clean_system = QAction(tr("Clean System..."), self)
            act_clean_system.setShortcut(QKeySequence("Ctrl+Shift+C"))
            act_clean_system.triggered.connect(self.cmd_CleanSystem)
            self.tools_menu.addAction(act_clean_system)
            self._add_cmd_action("cm_CleanSystem", act_clean_system)

        if feature_available("app_uninstall"):
            act_uninstall_app = QAction(tr("Uninstall App..."), self)
            act_uninstall_app.setShortcut(QKeySequence("Ctrl+Shift+U"))
            act_uninstall_app.triggered.connect(self.cmd_UninstallApp)
            self.tools_menu.addAction(act_uninstall_app)
            self._add_cmd_action("cm_UninstallApp", act_uninstall_app)
        return self.tools_menu

    def _build_config_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Configuration menu."""
        # 9. Configuration Menu
        config_menu = menubar.addMenu(tr("Configuration"))
        act_conf_hotlist = QAction(tr("Configuration of Directory Hotlist"), self)
        act_conf_hotlist.setMenuRole(QAction.MenuRole.NoRole)
        act_conf_hotlist.triggered.connect(self.cmd_ConfigDirHotList)
        config_menu.addAction(act_conf_hotlist)
        self._add_cmd_action("cm_ConfigDirHotList", act_conf_hotlist)

        act_conf_assoc = QAction(tr("Configuration of File &Associations"), self)
        act_conf_assoc.setMenuRole(QAction.MenuRole.NoRole)
        act_conf_assoc.triggered.connect(self.cmd_FileAssoc)
        config_menu.addAction(act_conf_assoc)
        self._add_cmd_action("cm_FileAssoc", act_conf_assoc)

        act_conf_tabs = QAction(tr("Configuration of folder tabs"), self)
        act_conf_tabs.setMenuRole(QAction.MenuRole.NoRole)
        act_conf_tabs.triggered.connect(self.cmd_ConfigFolderTabs)
        config_menu.addAction(act_conf_tabs)
        self._add_cmd_action("cm_ConfigFolderTabs", act_conf_tabs)

        act_conf_archivers = QAction(tr("Configuration of Archivers"), self)
        act_conf_archivers.setMenuRole(QAction.MenuRole.NoRole)
        act_conf_archivers.triggered.connect(self.cmd_ConfigArchivers)
        config_menu.addAction(act_conf_archivers)
        self._add_cmd_action("cm_ConfigArchivers", act_conf_archivers)
        config_menu.addSeparator()

        act_save_pos = QAction(tr("Save Position"), self)
        act_save_pos.setToolTip(tr("Save current window position, size and splitter proportions"))
        act_save_pos.setStatusTip(tr("Save current window position, size and splitter proportions"))
        act_save_pos.triggered.connect(self.cmd_ConfigSavePos)
        config_menu.addAction(act_save_pos)
        self._add_cmd_action("cm_ConfigSavePos", act_save_pos)

        act_save_settings = QAction(tr("Save Settings"), self)
        act_save_settings.triggered.connect(self.cmd_ConfigSaveSettings)
        config_menu.addAction(act_save_settings)
        self._add_cmd_action("cm_ConfigSaveSettings", act_save_settings)
        config_menu.addSeparator()

        act_export = QAction(tr("&Export Configuration..."), self)
        act_export.triggered.connect(self.cmd_ExportConfiguration)
        config_menu.addAction(act_export)
        self._add_cmd_action("cm_ExportConfiguration", act_export)

        act_import = QAction(tr("&Import Configuration..."), self)
        act_import.triggered.connect(self.cmd_ImportConfiguration)
        config_menu.addAction(act_import)
        self._add_cmd_action("cm_ImportConfiguration", act_import)
        config_menu.addSeparator()

        act_open_config_dir = QAction(tr("Open Configuration Directory"), self)
        act_open_config_dir.triggered.connect(self.cmd_OpenConfigDirectory)
        config_menu.addAction(act_open_config_dir)
        self._add_cmd_action("cm_OpenConfigDirectory", act_open_config_dir)
        config_menu.addSeparator()

        from atbcmder.platform.capabilities import feature_available
        if feature_available("app_sandbox"):
            act_permission = QAction(tr("Grant Filesystem Access"), self)
            act_permission.triggered.connect(self.cmd_GrantFilesystemAccess)
            config_menu.addAction(act_permission)
            self._add_cmd_action("cm_GrantFilesystemAccess", act_permission)
            config_menu.addSeparator()

        # Keep a visible Preferences entry inside the Configuration menu (NoRole);
        # on macOS, Qt moves any PreferencesRole action out of its QMenu into the
        # application menu, so we add a dedicated PreferencesRole action that owns
        # the cm_Options shortcut (Cmd+,) without creating an ambiguous shortcut.
        act_options_menu = QAction(tr("Preferences..."), self)
        act_options_menu.setMenuRole(QAction.MenuRole.NoRole)
        act_options_menu.triggered.connect(self.cmd_Options)
        config_menu.addAction(act_options_menu)
        self._act_config_options = act_options_menu

        if sys.platform == "darwin":
            act_options = QAction(tr("Preferences..."), self)
            act_options.setMenuRole(QAction.MenuRole.PreferencesRole)
            act_options.triggered.connect(self.cmd_Options)
            config_menu.addAction(act_options)
            self._add_cmd_action("cm_Options", act_options)
            act_options_menu.setToolTip(act_options.toolTip())
            act_options_menu.setStatusTip(act_options.statusTip())
        else:
            self._add_cmd_action("cm_Options", act_options_menu)

        # Operations Panel — background transfer queue viewer
        act_ops = QAction(tr("Background &Operations..."), self)
        act_ops.triggered.connect(self.cmd_OperationsViewer)
        config_menu.addAction(act_ops)
        self._add_cmd_action("cm_OperationsPanel", act_ops)
        return config_menu

    def _build_help_menu(self, menubar: QMenuBar) -> QMenu:
        """Build the top-level Help menu."""
        # 9. Help Menu
        help_menu = menubar.addMenu(tr("Help"))
        act_contents = QAction(tr("&Contents"), self)
        act_contents.triggered.connect(self.cmd_HelpIndex)
        help_menu.addAction(act_contents)
        self._add_cmd_action("cm_HelpIndex", act_contents)

        act_tutorial = QAction(tr("Interactive &Tutorial..."), self)
        act_tutorial.triggered.connect(self.cmd_Tutorial)
        help_menu.addAction(act_tutorial)
        self._add_cmd_action("cm_Tutorial", act_tutorial)

        act_whats_new = QAction(tr("Release &Notes"), self)
        act_whats_new.triggered.connect(self._show_whats_new)
        help_menu.addAction(act_whats_new)
        self._add_cmd_action("cm_ReleaseNotes", act_whats_new)

        try:
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog  # noqa: F401
            act_upgrade = QAction(tr("Check for &Updates"), self)
            act_upgrade.triggered.connect(self.cmd_CheckForUpdates)
            help_menu.addAction(act_upgrade)
            self._add_cmd_action("cm_CheckForUpdates", act_upgrade)
            self._add_cmd_action("cm_CheckForUpdate", act_upgrade)
        except ImportError:
            pass  # App Store build: upgrade module excluded by Nuitka

        act_keyboard = QAction(tr("&Keyboard"), self)
        act_keyboard.triggered.connect(self.cmd_Keyboard)
        help_menu.addAction(act_keyboard)
        self._add_cmd_action("cm_Keyboard", act_keyboard)

        act_visit = QAction(tr("&Visit ATBCmder Website"), self)
        act_visit.triggered.connect(self.cmd_VisitHomePage)
        help_menu.addAction(act_visit)
        self._add_cmd_action("cm_VisitHomePage", act_visit)
        help_menu.addSeparator()

        from atbcmder.platform.capabilities import feature_available
        if feature_available("storekit_licensing"):
            act_license = QAction(tr("&License & Registration..."), self)
            act_license.triggered.connect(self.cmd_License)
            help_menu.addAction(act_license)
            self._add_cmd_action("cm_License", act_license)
        else:
            act_get_macos = QAction(tr("Get ATBCmder for &macOS..."), self)
            act_get_macos.triggered.connect(self.cmd_GetMacOSVersion)
            help_menu.addAction(act_get_macos)
            self._add_cmd_action("cm_GetMacOSVersion", act_get_macos)

        act_about = QAction(tr("&About"), self)
        act_about.setMenuRole(QAction.MenuRole.AboutRole)
        act_about.triggered.connect(self.cmd_About)
        help_menu.addAction(act_about)
        self._add_cmd_action("cm_About", act_about)
        return help_menu

    def _on_hotkeys_changed(self) -> None:
        self._sync_menu_shortcuts()

    def _update_tabs_menu_state(self) -> None:
        """Refresh tab lock action labels and checked state before showing the Tabs menu."""
        from ..core.tab_lock import LOCK_NORMAL, LOCK_PATH_RESETS

        act_toggle = getattr(self, "act_toggle_lock_tab", None)
        act_subdirs = getattr(self, "act_lock_tab_subdirs", None)
        if act_toggle is None or act_subdirs is None:
            return
        panel = getattr(self, "active_panel", None)
        tab = panel.current_tab() if panel is not None else None
        if tab is None:
            act_toggle.setEnabled(False)
            act_subdirs.setEnabled(False)
            act_subdirs.setChecked(False)
            return
        is_locked = tab.lock_mode != LOCK_NORMAL
        act_toggle.setEnabled(True)
        act_toggle.setText(tr("Unlock tab") if is_locked else tr("Lock this tab"))
        act_subdirs.setEnabled(True)
        act_subdirs.setChecked(tab.lock_mode == LOCK_PATH_RESETS)

    def _sync_menu_shortcuts(self) -> None:
        from atbcmder.core.hotkeys import HotkeyManager
        from PySide6.QtGui import QKeySequence
        from atbcmder.core.cmd_registry import get_registry

        mgr = HotkeyManager()
        reg = get_registry()

        for cmd, actions in list(self._cmd_actions.items()):
            # Filter valid (non-deleted) QAction objects
            valid_actions: list[QAction] = []
            for a in actions:
                try:
                    _ = a.objectName()
                    valid_actions.append(a)
                except (RuntimeError, ReferenceError):
                    pass
            if not valid_actions:
                continue

            canonical_cmd = CMD_ALIASES.get(cmd, cmd)
            info = reg.get_info(canonical_cmd) or reg.get_info(cmd)
            if info:
                canonical_cmd = info.id

            ctx = info.hotkey_context if info else None
            keys: list[str] = []
            if ctx:
                keys = mgr.keys_for_command(canonical_cmd, ctx)
            if not keys and ctx != "Main":
                keys = mgr.keys_for_command(canonical_cmd, "Main")
            if not keys and ctx != "FilePanel":
                keys = mgr.keys_for_command(canonical_cmd, "FilePanel")

            # Fallback to checking the alias command ID directly if keys not found
            if not keys and cmd != canonical_cmd:
                keys = mgr.keys_for_command(cmd, "Main") or mgr.keys_for_command(cmd, "FilePanel")

            # On macOS, ensure Cmd+Up is the primary display shortcut for parent directory
            if sys.platform == "darwin" and canonical_cmd == "cm_ChangeDirToParent":
                keys = sorted(keys, key=lambda k: 0 if k in ("Ctrl+Up", "Cmd+Up") else 1)

            qkeys = [QKeySequence(k) for k in keys]
            for action in valid_actions:
                try:
                    if action.property("is_toolbar_action"):
                        action.setShortcuts([])
                        action.setToolTip("")
                    else:
                        action.setShortcuts(qkeys)
                except (RuntimeError, ReferenceError):
                    pass

    def _build_favorites_menu(self) -> None:
        fixed = (self._act_fav_save, self._act_fav_resave, self._act_fav_reload, self._act_conf_favtabs)
        # QMenu.clear() would delete the fixed actions once _init_menu has reparented them to
        # this menu, so remove every entry and delete only the per-set ones built below.
        for act in self._fav_menu.actions():
            self._fav_menu.removeAction(act)
            if not any(act is f for f in fixed):
                act.deleteLater()

        # Re-add standard actions
        for act in fixed:
            self._fav_menu.addAction(act)

        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()

        if sets:
            self._fav_menu.addSeparator()

            # Show active one with a checkmark if we can determine it
            from atbcmder.core.fav_tab_config import FavTabConfig
            last_loaded = FavTabConfig().get_last_loaded()

            for s in sets:
                act = self._fav_menu.addAction(str(s.name))
                _disable_menu_role_heuristic(act)
                act.setCheckable(True)
                if s.name == last_loaded:
                    act.setChecked(True)
                act.triggered.connect(lambda checked=False, name=s.name: self._load_favorite_set(name))


    def _open_with_app(self, app_path: str, selected_paths: list[str]) -> None:
        """Launch a specific application with the selected paths."""
        try:
            if sys.platform == "darwin":
                command = ["open", "-a", app_path] + selected_paths
            else:
                command = [app_path] + selected_paths
            work_dir = self.active_panel.current_model().current_path if self.active_panel and self.active_panel.current_model() else ""
            self._launch_external(command, work_dir, use_work_dir=False)
        except Exception as e:
            QMessageBox.critical(self, tr("Error"), safe_tr("Failed to launch application:\n%s", str(e)))

    def _open_with_other(self, selected_paths: list[str]) -> None:
        """Prompt user to select an application and launch it with selected paths."""
        if sys.platform == "darwin":
            default_dir = "/Applications"
            app_filter = tr("Applications (*.app)")
        else:
            default_dir = str(Path.home())
            app_filter = tr("All Files (*)")

        app_path, _ = QFileDialog.getOpenFileName(
            self, tr("Select Application"), default_dir, app_filter
        )
        if app_path:
            self._open_with_app(app_path, selected_paths)

    def _reveal_in_finder(self, selected_paths: list[str]) -> None:
        """Reveal the selected paths in macOS Finder."""
        if not selected_paths:
            return
        if sys.platform != "darwin":
            from atbcmder.platform.file_manager import reveal_paths_in_file_manager
            reveal_paths_in_file_manager(selected_paths)
            return

        import logging
        import os
        import subprocess
        existing = [
            p for p in selected_paths
            if p and not p.startswith("vfs://") and os.path.lexists(p)
        ]
        if not existing:
            return
        try:
            subprocess.Popen(["open", "-R", *existing])
        except OSError as e:
            logging.getLogger(__name__).error("Failed to reveal %s in Finder: %s", existing, e)
