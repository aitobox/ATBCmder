"""
Panel navigation, sorting, marking and tab commands.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QInputDialog

from ..core.command_params import bool_value, param_value
from ..core.i18n import tr
from ..utils.path_utils import expand_path, real_home
from .image_viewer import is_image_file
from .main_window_support import _sort_model_once


class PanelCommandsMixin:
    """Panel navigation, sorting, marking and tab commands. Mixed into ``MainWindow``."""

    def _get_panel_file_list(self) -> list[str] | None:
        """Return a sorted list of file paths in the active panel for viewer navigation."""
        if not self.active_panel:
            return None
        model = self.active_panel.current_model()
        if not model or not hasattr(model, "entries"):
            return None
        return [e.path for e in model.entries if not e.is_dir and getattr(e, "name", "") != ".."]

    def _build_image_list(self, filepath: str) -> tuple[list[str], int]:
        """Build a list of image files for next/prev navigation.

        In flat view, the list is built from the model's displayed entries
        (which may span many subdirectories).  Otherwise it falls back to
        scanning the file's parent directory on disk.
        """
        model = self.active_panel.current_model() if self.active_panel else None
        if model and getattr(model, "_flat_view", False):
            image_list = [e.path for e in model.entries
                          if not e.is_dir and is_image_file(e.path)]
            if not image_list:
                return [filepath], 0
            try:
                idx = image_list.index(filepath)
            except ValueError:
                idx = 0
            return image_list, idx
        # Non-flat: scan the parent directory on disk.
        d = os.path.dirname(filepath)
        try:
            names = sorted(os.listdir(d))
        except OSError:  # Unlistable parent: view just this file.
            return [filepath], 0
        image_list = [os.path.join(d, n) for n in names
                      if os.path.isfile(os.path.join(d, n)) and is_image_file(os.path.join(d, n))]
        if not image_list:
            return [filepath], 0
        try:
            idx = image_list.index(filepath)
        except ValueError:
            idx = 0
        return image_list, idx

    def cmd_TargetOpenDrives(self) -> None:
        target = self.right_panel if self.active_panel == self.left_panel else self.left_panel
        if target:
            target.drive_combo.showPopup()

    def cmd_ChangeDir(self, target_path: str) -> None:
        if "://" in target_path or target_path.startswith("vfs://"):
            path = target_path
        else:
            path = expand_path(target_path)
            if not os.path.isabs(path) and self.active_panel and self.active_panel.current_model():
                path = os.path.abspath(os.path.join(self.active_panel.current_model().current_path, path))
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.current_model().navigate_to(path)

    def cmd_ChangeDirToHome(self) -> None:
        self.cmd_ChangeDir(real_home())

    def cmd_ChangeDirToParent(self) -> None:
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.current_model().navigate_parent()

    def cmd_ChangeDirToRoot(self) -> None:
        panel = self.active_panel
        if panel and hasattr(panel, "change_dir_to_root"):
            panel.change_dir_to_root()
        else:
            self.cmd_ChangeDir("/")

    def cmd_Open(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        tab = self.active_panel.current_tab()
        if not model or not view or not tab:
            return
        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry:
                tab._on_activated_entry(entry)

    def cmd_GoToFirstEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model and model.rowCount() > 0:
            view.setCurrentIndex(model.index(0, 0))

    def cmd_GoToLastEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model and model.rowCount() > 0:
            view.setCurrentIndex(model.index(model.rowCount() - 1, 0))

    def cmd_GoToFirstFile(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            for row in range(model.rowCount()):
                entry = model.entry_at(row)
                if entry and not entry.is_dir:
                    view.setCurrentIndex(model.index(row, 0))
                    break

    def cmd_GoToLastFile(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            for row in reversed(range(model.rowCount())):
                entry = model.entry_at(row)
                if entry and not entry.is_dir:
                    view.setCurrentIndex(model.index(row, 0))
                    break

    def cmd_GoToNextEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model:
            row = view.currentIndex().row()
            if row < model.rowCount() - 1:
                view.setCurrentIndex(model.index(row + 1, 0))

    def cmd_GoToPrevEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model:
            row = view.currentIndex().row()
            if row > 0:
                view.setCurrentIndex(model.index(row - 1, 0))

    def cmd_FocusCmdLine(self) -> None:
        self.cmd_edit.setFocus()

    def cmd_FocusSwap(self) -> None:
        self.toggle_panel_focus()

    def cmd_FocusTreeView(self) -> None:
        """Move the focus between the folder tree and the file list of the active panel."""
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab is None:
            return
        if tab.get_tree_mode() != "split":
            self._show_panel_message(tr("Show the folder tree beside the files first: Show > Tree View (Split)."), 4000)
            return
        tree = tab.tree_view
        focused = QApplication.focusWidget()
        if focused is not None and (focused is tree or tree.isAncestorOf(focused)):
            tab.view.setFocus()
        else:
            tree.setFocus()

    def cmd_Exchange(self) -> None:
        if not self.left_panel or not self.right_panel:
            return
        left_m = self.left_panel.current_model()
        right_m = self.right_panel.current_model()
        if not left_m or not right_m:
            return
        left_path = left_m.current_path
        right_path = right_m.current_path
        left_m.navigate_to(right_path)
        right_m.navigate_to(left_path)

    def cmd_EditPath(self) -> None:
        if not self.active_panel:
            return
        if hasattr(self.active_panel, "start_edit_path"):
            self.active_panel.start_edit_path()
        elif hasattr(self.active_panel, "path_edit"):
            self.active_panel.path_edit.setFocus()
            self.active_panel.path_edit.selectAll()

    def _apply_panel_sort(self, panel, col_index: int, order: Qt.SortOrder | None = None) -> None:
        if not panel:
            return
        model = panel.current_model()
        if not model:
            return
        if order is None:
            order = Qt.SortOrder.AscendingOrder
            if model._sort_col == col_index:
                order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
        tab = panel.current_tab()
        view = tab.table_view if tab and getattr(tab, "table_view", None) else None
        _sort_model_once(view, model, col_index, order)

    def _sort_active_panel(self, col_index: int) -> None:
        self._apply_panel_sort(self.active_panel, col_index)

    def cmd_SortByName(self) -> None: self._sort_active_panel(0)
    def cmd_SortByExt(self) -> None: self._sort_active_panel(1)
    def cmd_SortBySize(self) -> None: self._sort_active_panel(2)
    def cmd_SortByDate(self) -> None: self._sort_active_panel(3)
    def cmd_SortByAttr(self) -> None: self._sort_active_panel(4)
    def cmd_ReverseOrder(self) -> None:
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if model:
            order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            self._apply_panel_sort(panel, model._sort_col, order)

    def cmd_SortDescending(self) -> None:
        """Sort the active panel's current column in descending order."""
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if model:
            self._apply_panel_sort(panel, model._sort_col, Qt.SortOrder.DescendingOrder)

    def cmd_SortCaseSensitive(self) -> None:
        """Toggle case-sensitive name sorting (Preferences > File Views) and re-sort both panels."""
        enabled = not self._cfg.get("view", "sort_case_sensitive", default=False)
        self._cfg.set("view", "sort_case_sensitive", enabled)
        self._cfg.save()
        self._resort_all_tabs()
        self._show_panel_message(
            tr("Case-sensitive sorting is on.") if enabled else tr("Case-sensitive sorting is off."), 3000
        )

    def cmd_SortFolderFirst(self) -> None:
        """Toggle between folders first and folders mixed with files, then re-sort both panels."""
        folders_first = self._cfg.get("view", "sort_folder_mode", default="folders_first") != "folders_first"
        self._cfg.set("view", "sort_folder_mode", "folders_first" if folders_first else "mixed")
        self._cfg.save()
        self._resort_all_tabs()
        self._show_panel_message(
            tr("Folders are sorted first.") if folders_first else tr("Folders are sorted together with files."), 3000
        )

    def _resort_all_tabs(self) -> None:
        for panel in (self.left_panel, self.right_panel):
            for tab in getattr(panel, "tabs", []) if panel else []:
                model = getattr(tab, "model", None)
                if model is not None:
                    model.sort(model._sort_col, model._sort_order)

    def cmd_SortReverse(self) -> None:
        """Alias for cmd_ReverseOrder."""
        self.cmd_ReverseOrder()

    def cmd_SetSortMode(self, *params: str) -> None:
        """Change the global sort settings from DC ``key=value`` parameters and re-sort.

        Keys (as in DC's ``cm_SetSortMode``): ``casesensitivity`` (notsensitive, locale,
        charvalue), ``foldermode`` (nameshowfirst, likefileshowfirst, likefile),
        ``natural`` and ``special`` (booleans), ``newfiles`` (top, topafterdirectories,
        sortedposition, bottom) and ``updatedfiles`` (nochange, sameasnewfiles,
        sortedposition). Unknown values are ignored, like DC does.
        """
        cfg = self._cfg
        case = param_value(params, "casesensitivity")
        if case in ("notsensitive", "locale"):
            cfg.set("view", "sort_case_sensitive", False)
        elif case == "charvalue":
            cfg.set("view", "sort_case_sensitive", True)
        folder_mode = {
            "nameshowfirst": "folders_first",
            "likefileshowfirst": "folders_first",
            "likefile": "mixed",
        }.get(param_value(params, "foldermode") or "")
        if folder_mode:
            cfg.set("view", "sort_folder_mode", folder_mode)
        for key, cfg_key in (("natural", "sort_natural"), ("special", "sort_special")):
            state = bool_value(param_value(params, key))
            if state is not None:
                cfg.set("view", cfg_key, state)
        new_files = {
            "top": "top",
            "topafterdirectories": "top",
            "sortedposition": "sorted",
            "bottom": "bottom",
        }.get(param_value(params, "newfiles") or "")
        if new_files:
            cfg.set("view", "new_files_position", new_files)
        updated = param_value(params, "updatedfiles")
        if updated == "nochange":
            cfg.set("view", "updated_files_position", "no_change")
        elif updated == "sameasnewfiles":
            # The port's "updated files" setting has no sorted position: keep it unchanged then.
            same = cfg.get("view", "new_files_position", default="sorted")
            if same in ("top", "bottom"):
                cfg.set("view", "updated_files_position", same)
        cfg.save()
        self._resort_all_tabs()

    def cmd_UniversalSingleDirectSort(self, *params: str) -> None:
        """Sort one panel by one column (DC ``panel=``, ``column=`` and ``order=`` parameters).

        Defaults: the active panel, the name column, ascending. ``panel`` is active,
        inactive, left or right; ``column`` is name, ext, size or datetime; ``order`` is
        ascending or descending.
        """
        panel = {
            "inactive": self._opposite_panel(),
            "left": self.left_panel,
            "right": self.right_panel,
        }.get(param_value(params, "panel") or "", self.active_panel)
        column = {"ext": 1, "size": 2, "datetime": 3}.get(param_value(params, "column") or "", 0)
        order = (
            Qt.SortOrder.DescendingOrder
            if param_value(params, "order") == "descending"
            else Qt.SortOrder.AscendingOrder
        )
        self._apply_panel_sort(panel, column, order)

    # Panel-specific sorting commands
    def cmd_LeftSortByName(self) -> None:
        self._apply_panel_sort(self.left_panel, 0, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByExt(self) -> None:
        self._apply_panel_sort(self.left_panel, 1, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortBySize(self) -> None:
        self._apply_panel_sort(self.left_panel, 2, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByDate(self) -> None:
        self._apply_panel_sort(self.left_panel, 3, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByAttr(self) -> None:
        self._apply_panel_sort(self.left_panel, 4, Qt.SortOrder.AscendingOrder)
    def cmd_LeftReverseOrder(self) -> None:
        panel = self.left_panel
        model = panel.current_model() if panel else None
        if model:
            order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            self._apply_panel_sort(panel, model._sort_col, order)

    def cmd_RightSortByName(self) -> None:
        self._apply_panel_sort(self.right_panel, 0, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByExt(self) -> None:
        self._apply_panel_sort(self.right_panel, 1, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortBySize(self) -> None:
        self._apply_panel_sort(self.right_panel, 2, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByDate(self) -> None:
        self._apply_panel_sort(self.right_panel, 3, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByAttr(self) -> None:
        self._apply_panel_sort(self.right_panel, 4, Qt.SortOrder.AscendingOrder)
    def cmd_RightReverseOrder(self) -> None:
        panel = self.right_panel
        model = panel.current_model() if panel else None
        if model:
            order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            self._apply_panel_sort(panel, model._sort_col, order)

    def cmd_MarkInvert(self) -> None:
        m = self.active_panel.current_model() if self.active_panel else None
        if m: m.invert_selection()

    def cmd_MarkMarkAll(self) -> None:
        m = self.active_panel.current_model() if self.active_panel else None
        if m: m.select_all()

    def cmd_MarkUnmarkAll(self) -> None:
        m = self.active_panel.current_model() if self.active_panel else None
        if m: m.deselect_all()

    def cmd_MarkCurrentName(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    model.select_by_pattern(entry.name)

    def _mark_current_name_ext(self, select: bool) -> None:
        """Select or deselect all entries sharing the current file's extension."""
        panel = getattr(self, "active_panel", None)
        if not panel:
            return
        model = panel.current_model()
        view = panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if entry and entry.name != ".." and not entry.is_dir and entry.ext:
            pattern = f"*.{entry.ext}"
            if select:
                model.select_by_pattern(pattern)
            else:
                model.deselect_by_pattern(pattern)

    def cmd_MarkCurrentNameExt(self) -> None:
        self._mark_current_name_ext(select=True)

    def _mark_current_path(self, select: bool) -> None:
        """Select or deselect every file in the same folder as the file under the cursor."""
        panel = getattr(self, "active_panel", None)
        model = panel.current_model() if panel else None
        view = panel.current_view() if panel else None
        if not model or not view:
            return
        entry = model.entry_at(view.currentIndex().row())
        if entry is None or entry.name == "..":
            return
        model.select_files_in_dir(os.path.dirname(os.path.normpath(entry.path)), select)

    def cmd_MarkCurrentPath(self) -> None:
        """Select all files in the folder of the file under the cursor (useful in flat view)."""
        self._mark_current_path(select=True)

    def cmd_UnmarkCurrentName(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    model.deselect_by_pattern(entry.name)

    def cmd_UnmarkCurrentNameExt(self) -> None:
        self._mark_current_name_ext(select=False)

    def cmd_UnmarkCurrentPath(self) -> None:
        """Deselect all files in the folder of the file under the cursor."""
        self._mark_current_path(select=False)

    def cmd_CloseAllTabs(self) -> None:
        panel = self.active_panel
        if len(panel.tabs) <= 1:
            return
        if self._cfg.get("tabs", "confirm_close_all", default=True):
            res = QMessageBox.question(
                self,
                tr("Close All Tabs"),
                tr("Do you really want to close all tabs?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        while len(panel.tabs) > 1:
            closed = panel.close_tab(1)
            if not closed:
                break

    def cmd_CloseDuplicateTabs(self) -> None:
        panel = self.active_panel
        paths = set()
        to_close = []
        for i, tab in enumerate(panel.tabs):
            if tab.model.current_path in paths:
                to_close.append(i)
            else:
                paths.add(tab.model.current_path)
        for index in reversed(to_close):
            panel.close_tab(index)

    def cmd_NextTab(self) -> None:
        panel = self.active_panel
        idx = (panel.tab_widget.currentIndex() + 1) % panel.tab_widget.count()
        panel.tab_widget.setCurrentIndex(idx)

    def cmd_PrevTab(self) -> None:
        panel = self.active_panel
        idx = (panel.tab_widget.currentIndex() - 1) % panel.tab_widget.count()
        panel.tab_widget.setCurrentIndex(idx)

    def cmd_ActivateTabByIndex(self, index: int) -> None:
        panel = self.active_panel
        if 0 <= index < panel.tab_widget.count():
            panel.tab_widget.setCurrentIndex(index)

    def cmd_MoveTabLeft(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        if idx > 0:
            panel.tab_widget.tabBar().moveTab(idx, idx - 1)
            panel.tab_widget.setCurrentIndex(idx - 1)

    def cmd_MoveTabRight(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        if idx >= 0 and idx < panel.tab_widget.count() - 1:
            panel.tab_widget.tabBar().moveTab(idx, idx + 1)
            panel.tab_widget.setCurrentIndex(idx + 1)

    def cmd_RenameTab(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        if idx >= 0:
            new_name, ok = QInputDialog.getText(self, tr("Rename Tab"), tr("Enter new tab name:"))
            if ok and new_name:
                panel.tab_widget.setTabText(idx, new_name)
                if 0 <= idx < len(panel.tabs):
                    tab = panel.tabs[idx]
                    tab.custom_title = new_name
                    model = panel.current_model()
                    tab.custom_title_path = model.current_path if model else None

    def cmd_OpenDirInNewTab(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry and entry.is_dir:
                    reuse = self._cfg.get("tabs", "reuse_tab_when_possible", default=True)
                    self.active_panel.add_tab(entry.path, reuse_existing=reuse)

    def cmd_CopyAllTabsToOpposite(self) -> None:
        source = self.active_panel
        dest = self._opposite_panel()
        if source and dest:
            for tab in source.tabs:
                dest.add_tab(tab.model.current_path)

    def _set_current_tab_lock_mode(self, mode: str) -> None:
        panel = self.active_panel
        if panel is None or panel.current_tab() is None:
            return
        if hasattr(panel, "set_tab_lock_mode"):
            panel.set_tab_lock_mode(panel.tab_widget.currentIndex(), mode)
        else:
            panel.current_tab().lock_mode = mode

    def cmd_SetTabOptionNormal(self) -> None:
        """Unlock current tab — normal navigation mode."""
        self._set_current_tab_lock_mode("normal")

    def cmd_SetTabOptionLock(self) -> None:
        """Lock current tab — directory changes open in a new adjacent tab."""
        self._set_current_tab_lock_mode("locked")

    def cmd_SetTabOptionLockWithSubdirs(self) -> None:
        """Lock current tab, allowing directory changes; the tab resets to its lock path."""
        self._set_current_tab_lock_mode("locked_with_subdirs")

    def cmd_SetTabOptionLockNoNavigation(self) -> None:
        """Fully lock current tab — directory changes are refused."""
        self._set_current_tab_lock_mode("locked_no_nav")

    def _panels_for_tab_params(self, params: tuple[str, ...]) -> list:
        """Panels named by DC's ``side=`` (left, right, active, inactive, both) or legacy ``LeftTabs``... words."""
        from ..core.command_params import param_value

        first = params[0] if params else ""
        if first and "=" not in first:
            side = {"LeftTabs": "left", "RightTabs": "right", "InactiveTabs": "inactive", "BothTabs": "both"}.get(first, "active")
        else:
            side = param_value(params, "side") or "active"
        panels = {
            "left": [self.left_panel],
            "right": [self.right_panel],
            "inactive": [self._opposite_panel()],
            "both": [self.left_panel, self.right_panel],
        }.get(side, [self.active_panel])
        return [p for p in panels if p is not None]

    def _set_all_tabs_lock_mode(self, mode: str, params: tuple[str, ...]) -> None:
        for panel in self._panels_for_tab_params(params):
            for index in range(len(panel.tabs)):
                panel.set_tab_lock_mode(index, mode)

    def cmd_SetAllTabsOptionNormal(self, *params: str) -> None:
        """Unlock every tab of the active panel (DC ``side=`` picks left, right, inactive or both)."""
        self._set_all_tabs_lock_mode("normal", params)

    def cmd_SetAllTabsOptionDirsInNewTab(self, *params: str) -> None:
        """Lock every tab so that folder changes open in a new tab."""
        self._set_all_tabs_lock_mode("locked", params)

    def cmd_SetAllTabsOptionPathLocked(self, *params: str) -> None:
        """Lock every tab and refuse folder changes."""
        self._set_all_tabs_lock_mode("locked_no_nav", params)

    def cmd_SetAllTabsOptionPathResets(self, *params: str) -> None:
        """Lock every tab, allowing folder changes that reset to the tab's folder."""
        self._set_all_tabs_lock_mode("locked_with_subdirs", params)

    def cmd_ToggleLockTab(self) -> None:
        """Toggle lock state of current tab: unlocked -> locked, any locked mode -> normal."""
        from ..core.tab_lock import LOCK_DIRS_IN_NEW_TAB, LOCK_NORMAL

        panel = self.active_panel
        if panel is None:
            return
        tab = panel.current_tab()
        if tab is None:
            return
        target_mode = LOCK_DIRS_IN_NEW_TAB if tab.lock_mode == LOCK_NORMAL else LOCK_NORMAL
        self._set_current_tab_lock_mode(target_mode)

    def _tab_path(self, panel, tab=None) -> str:
        if panel is None:
            return ""
        target_tab = tab or panel.current_tab()
        model = getattr(target_tab, "model", None) if target_tab else panel.current_model()
        path = getattr(model, "current_path", "") if model else ""
        if not path and target_tab is not None:
            path = getattr(target_tab, "initial_path", "") or ""
        return path

    def cmd_DuplicateTab(self) -> None:
        """Duplicate the active tab in the active panel."""
        panel = getattr(self, "active_panel", None)
        path = self._tab_path(panel)
        if panel is not None and path:
            panel.add_tab(path)

    def cmd_CloseOtherTabs(self) -> None:
        """Close all unlocked tabs in the active panel except the current tab."""
        panel = getattr(self, "active_panel", None)
        if panel is None or len(panel.tabs) <= 1:
            return
        current_tab = panel.current_tab()
        for idx in range(len(panel.tabs) - 1, -1, -1):
            if len(panel.tabs) <= 1:
                break
            tab = panel.tabs[idx]
            if tab is current_tab:
                continue
            if getattr(tab, "lock_mode", "normal") != "normal":
                continue
            panel.close_tab(idx, skip_confirm=True)

    def cmd_CopyTabToOtherPanel(self) -> None:
        """Open a copy of the active tab's path in the opposite panel."""
        source = getattr(self, "active_panel", None)
        dest = self._opposite_panel() if hasattr(self, "_opposite_panel") else None
        path = self._tab_path(source)
        if dest is not None and path:
            dest.add_tab(path)

    def cmd_MoveTabToOtherPanel(self) -> None:
        """Move the active unlocked tab to the opposite panel when multiple tabs exist."""
        source = getattr(self, "active_panel", None)
        dest = self._opposite_panel() if hasattr(self, "_opposite_panel") else None
        if source is None or dest is None or len(source.tabs) <= 1:
            return
        idx = source.tab_widget.currentIndex()
        if not (0 <= idx < len(source.tabs)):
            return
        tab = source.tabs[idx]
        if getattr(tab, "lock_mode", "normal") != "normal":
            return
        path = self._tab_path(source, tab)
        if not path:
            return
        dest.add_tab(path)
        source.close_tab(idx, skip_confirm=True)

    def _new_tab_in_panel(self, panel) -> None:
        path = self._tab_path(panel)
        if panel is not None and path:
            panel.add_tab(path)

    def cmd_NewTabLeft(self) -> None:
        """Open a new tab in the left file panel."""
        self._new_tab_in_panel(getattr(self, "left_panel", None))

    def cmd_NewTabRight(self) -> None:
        """Open a new tab in the right file panel."""
        self._new_tab_in_panel(getattr(self, "right_panel", None))

    def cmd_MaximizeWindow(self) -> None:
        """Maximize the main application window."""
        self.showMaximized()

    def cmd_MinimizeWindow(self) -> None:
        """Minimize the main application window."""
        self.showMinimized()

    def cmd_RestoreWindow(self) -> None:
        """Restore the main application window from minimized/maximized state."""
        self.showNormal()
