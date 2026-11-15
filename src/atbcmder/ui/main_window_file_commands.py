"""
File commands: make dir, rename, links, selection, clipboard and related ``cm_*`` handlers.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import (
    QLineEdit,
    QMessageBox,
    QDialog,
    QInputDialog,
    QApplication,
    QFileDialog,
)

from ..core.theme_manager import ThemeManager
from ..core.i18n import tr, safe_tr
from ..core.fs_model import NUM_COLS, COL_IDX
from ..core.file_ops import CopyMoveWorker, make_directory, rename_file
from ..core.operation_log import LogCategory, LogStatus, log_operation
from .file_panel import FilePanel
from .main_window_support import _safe_delete_later


class FileCommandsMixin:
    """File commands: make dir, rename, links, selection, clipboard and related ``cm_*`` handlers. Mixed into ``MainWindow``."""

    def cmd_MakeDir(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        name, ok = QInputDialog.getText(self, tr("Create Directory"), tr("Enter folder name:"))
        if ok and name:
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                path = join_vfs_uri(model.current_path, name)
            else:
                path = os.path.join(model.current_path, name)
            res = make_directory(path)
            if not res.success:
                QMessageBox.critical(self, tr("Error"), res.message)
            else:
                model.request_focus(name)
            model.refresh()

    def cmd_RenameDialog(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if not entry or entry.name == "..":
            return

        new_name, ok = QInputDialog.getText(
            self, tr("Rename File"),
            safe_tr("Rename '%s' to:", entry.name),
            QLineEdit.EchoMode.Normal,
            entry.name
        )
        if ok and new_name and new_name != entry.name:
            from atbcmder.vfs.vfs_manager import sibling_path
            # Rename within the entry's own directory, not the panel path:
            # they differ in flat view and search tabs (issue #230).
            new_path = sibling_path(entry.path, new_name)
            res = rename_file(entry.path, new_path)
            if not res.success:
                QMessageBox.critical(self, tr("Error"), res.message)
            else:
                model.deselect_all()
            model.refresh()

    def cmd_Rename(self) -> None:
        view = self.active_panel.current_view()
        if not view:
            return
        index = view.currentIndex()
        if index.isValid():
            name_index = index.siblingAtColumn(0)
            if name_index.isValid():
                view.edit(name_index)

    def cmd_NewTab(self) -> None:
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.add_tab(self.active_panel.current_model().current_path)

    def cmd_CloseTab(self) -> None:
        if self.active_panel:
            idx = self.active_panel.tab_widget.currentIndex()
            if idx >= 0:
                self.active_panel.close_tab(idx)

    def cmd_Refresh(self) -> None:
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.current_model().refresh()

    def _apply_options_changes(self) -> None:
        self._minimize_to_tray_enabled = self._cfg.get("ui", "minimize_to_tray", default=False)
        self._update_tray_visibility()
        self._update_global_hotkey_status()
        self.left_panel.current_model().refresh()
        self.right_panel.current_model().refresh()
        # Apply column-width mode change immediately on the current views
        # (refresh is async; re-fit using the entries already in memory so
        # toggling auto-fit / fixed widths takes effect without a reload).
        for panel in (self.left_panel, self.right_panel):
            for tab in panel.tabs:
                if hasattr(tab, 'model') and tab.model:
                    tab.model.apply_auto_refresh_config()
                    tab.model.apply_color_tag_config()
                    # Immediately re-sort in-memory entries so that
                    # sort_folder_mode / sort_natural / sort_case changes
                    # (e.g. switching to "mixed") take visual effect at once,
                    # without waiting for the async refresh to complete.
                    m = tab.model
                    m.sort(m._sort_col, m._sort_order)
                if hasattr(tab, 'table_view') and tab.table_view:
                    from atbcmder.core.fs_model import COL_IDX
                    color_tag_col = COL_IDX.get("color_tag")
                    if color_tag_col is not None:
                        show_tags = self._cfg.get("view", "show_color_tags", default=False)
                        if not show_tags:
                            tab.table_view.setColumnHidden(color_tag_col, True)
                    # Column order/visibility from Options -> File Views (#237).
                    tab.table_view.apply_column_config()

            panel.quick_search_overlay.load_options()
            if hasattr(panel, "apply_tab_settings"):
                panel.apply_tab_settings()
            view = panel.current_view()
            if view is not None and hasattr(view, "_apply_column_widths"):
                view._apply_column_widths()

        # Apply global font size change immediately — no restart required.
        font_size = self._cfg.get("ui", "font_size", default=14)
        app = QApplication.instance()
        if app is not None:
            font = app.font()
            if font.pointSize() != font_size:
                font.setPointSize(font_size)
                app.setFont(font)

        # Refresh toolbar appearance (icon size, bar size, flat buttons, captions).
        self.apply_toolbar_appearance()
        self.apply_middle_toolbar_appearance()
        ThemeManager.instance().refresh()
        self._apply_footer_metrics()

    def cmd_Options(self, initial_page: str = None) -> None:
        # Temporarily pause the global hotkey listener while OptionsDialog is open
        # so the user can freely record/re-enter the global hotkey in QKeySequenceEdit.
        if getattr(self, "hotkey_worker", None) and self.hotkey_worker.isRunning():
            self.hotkey_worker.stop()
            self.hotkey_worker.wait(200)
        try:
            from .options.options_dialog import OptionsDialog
            dlg = OptionsDialog(self)
            if isinstance(initial_page, str):
                dlg._switch_to_page(initial_page)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._apply_options_changes()
        finally:
            self._update_global_hotkey_status()

    # ------------------------------------------------------------------
    # Link / Wipe / Space Calculation Commands
    # ------------------------------------------------------------------

    def cmd_SymLink(self) -> None:
        self._create_link(symbolic=True)

    def cmd_HardLink(self) -> None:
        self._create_link(symbolic=False)

    def _create_link(self, symbolic: bool) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        opp = self._opposite_panel()
        opp_model = opp.current_model() if opp else None
        if not opp_model:
            return
        dest_dir = opp_model.current_path
        if dest_dir.startswith("vfs://"):
            QMessageBox.warning(self, tr("Link Error"), tr("Links cannot be created on virtual/network filesystems."))
            return
        op_name = tr("Symbolic Link") if symbolic else tr("Hard Link")

        for src in sources:
            name = os.path.basename(src)
            dest = os.path.join(dest_dir, name)
            try:
                if symbolic:
                    os.symlink(src, dest)
                else:
                    os.link(src, dest)
                action = "Create symlink" if symbolic else "Create link"
                log_operation(
                    f"{action} {src} -> {dest}",
                    [LogCategory.COPY_MOVE_LINK],
                    LogStatus.SUCCESS,
                )
            except Exception as e:
                action = "Create symlink" if symbolic else "Create link"
                log_operation(
                    f"{action} {src} -> {dest}: {e}",
                    [LogCategory.COPY_MOVE_LINK],
                    LogStatus.ERROR,
                )
                QMessageBox.critical(self, safe_tr("Error Creating %s", op_name), safe_tr("Could not create link for %s:\n%s", name, e))

        self.left_panel.current_model().refresh()
        self.right_panel.current_model().refresh()

    def cmd_CalculateSpace(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return

        selected = list(model.selected_indices)
        if not selected:
            row = view.currentIndex().row()
            if row >= 0:
                selected = [row]

        prev = getattr(self, "_active_space_calc", None)
        if prev is not None:
            prev.cancel()
            pending = getattr(prev, "space_paths", set())
            for i, e in enumerate(model.entries):
                if e.size == -2 and e.path in pending:
                    e.size = -1
                    model._emit_row_changed(i)
            _safe_delete_later(prev)
        self._active_space_calc = None

        totals = {"files": 0, "dirs": 0, "size": 0}
        jobs = []
        from ..deep.dir_size_calc import DirSizeCalculator, DirSizeJob

        for row in selected:
            entry = model.entry_at(row)
            if not entry or entry.name == "..":
                continue
            if entry.is_dir:
                entry.size = -2  # sentinel: "calculating"
                model._emit_row_changed(row)
                jobs.append(DirSizeJob(row=row, path=entry.path))
            else:
                totals["files"] += 1
                totals["size"] += max(entry.size, 0)

        def _show_summary() -> None:
            from ..core.file_ops import _format_size
            msg = safe_tr(
                "Files: %d, Dirs: %d, Size: %s (%d bytes)",
                totals["files"], totals["dirs"], _format_size(totals["size"]), totals["size"],
            )
            self.active_panel.show_status_message(msg, 5000)
            QMessageBox.information(self, tr("Occupied Space"), msg)

        if not jobs:
            _show_summary()
            return

        # One cancellable background pass (issue #231): each folder is walked
        # once, and its size lands in the panel as well as in the summary.
        calc = DirSizeCalculator(max_workers=4, parent=self)
        current_path = model.current_path

        def _on_dir_done(row: int, path: str, files: int, dirs: int, size) -> None:
            totals["files"] += files
            totals["dirs"] += dirs
            totals["size"] += size
            if model.current_path != current_path:
                return
            e = model.entry_at(row)
            if e is None or e.path != path:
                row = next((i for i, c in enumerate(model.entries) if c.path == path), -1)
                e = model.entry_at(row) if row >= 0 else None
            if e is not None:
                e.size = size
                model._emit_row_changed(row)

        def _finish() -> None:
            try:
                model.path_changed.disconnect(_on_path_changed)
            except (RuntimeError, TypeError):
                pass
            if self._active_space_calc is calc:
                self._active_space_calc = None
            _safe_delete_later(calc)

        def _on_all_done() -> None:
            _finish()
            _show_summary()

        def _on_path_changed(new_path: str) -> None:
            if new_path != current_path and not calc.is_cancelled:
                calc.cancel()
                _finish()
                self._show_panel_message(tr("Calculation cancelled"), 2000)

        calc.dir_completed.connect(_on_dir_done)
        calc.all_completed.connect(_on_all_done)
        model.path_changed.connect(_on_path_changed)
        calc.add_jobs(jobs)
        calc.space_paths = {j.path for j in jobs}
        self._active_space_calc = calc
        calc.start()

    # ------------------------------------------------------------------
    # Selection Utilities & Clipboard Copies
    # ------------------------------------------------------------------

    def cmd_SaveSelection(self) -> None:
        model = self.active_panel.current_model()
        if model:
            model.save_selection()

    def cmd_RestoreSelection(self) -> None:
        model = self.active_panel.current_model()
        if model:
            model.restore_selection()

    def cmd_SaveSelectionToFile(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        filename, _ = QFileDialog.getSaveFileName(self, tr("Save Selection to File"), "", tr("Text Files (*.txt)"))
        if filename:
            model.save_selection_to_file(filename)

    def cmd_LoadSelectionFromFile(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load Selection from File"), "", tr("Text Files (*.txt)"))
        if filename:
            model.load_selection_from_file(filename)

    def cmd_LoadSelectionFromClip(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        clip_text = QApplication.clipboard().text()
        lines = {line.strip() for line in clip_text.splitlines() if line.strip()}
        model._selected.clear()
        for i, entry in enumerate(model.entries):
            if entry.name in lines:
                model._selected.add(i)
        model.dataChanged.emit(model.index(0, 0), model.index(len(model.entries) - 1, NUM_COLS - 1))
        model._emit_selection_changed()

    def cmd_CopyNamesToClip(self) -> None:
        paths = self._get_selected_or_current_paths()
        if paths:
            names = [os.path.basename(p) for p in paths]
            QApplication.clipboard().setText("\n".join(names))

    def cmd_CopyToClipboard(self) -> None:
        """Copy selected file path(s) to system clipboard."""
        paths = self._get_selected_or_current_paths()
        if paths:
            self.clipboard_service.copy(paths)

    def cmd_CutToClipboard(self) -> None:
        """Cut selected file path(s) to system clipboard."""
        paths = self._get_selected_or_current_paths()
        if paths:
            self.clipboard_service.cut(paths)

    def cmd_PasteFromClipboard(self) -> None:
        """Paste file(s) from system clipboard to active panel directory."""
        if self.active_panel and self.active_panel.current_model():
            target_dir = self.active_panel.current_model().current_path
            self.clipboard_service.paste(target_dir, callback=self._execute_clipboard_paste)

    def _execute_clipboard_paste(self, sources: list[str], dest_dir: str, move: bool) -> None:
        """Collect local copy names before starting any part of the transfer."""
        if move or "://" in dest_dir or any("://" in source for source in sources):
            self._execute_copy_move(sources, dest_dir, move)
            return
        from ..core.clipboard_copy import plan_clipboard_copy
        from .paste_rename_dialog import PasteRenameDialog

        def resolve(source: str, suggestion: str, reserved: set[str]) -> tuple[str, bool] | None:
            dialog = PasteRenameDialog(source, dest_dir, suggestion, reserved,
                                       multiple=len(sources) > 1, parent=self)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return None
                return dialog.name_edit.text(), dialog.auto_rename.isChecked()
            finally:
                dialog.deleteLater()

        try:
            destinations = plan_clipboard_copy(sources, dest_dir, resolve)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, tr("Copy"), str(exc))
            return
        if destinations:
            worker = CopyMoveWorker(list(destinations), dest_dir, destinations=destinations)
            self._start_copy_move_worker(worker, tr("Copy"))

    def cmd_PasteAsMove(self) -> None:
        """Paste file(s) from system clipboard as move operation."""
        if self.active_panel and self.active_panel.current_model():
            target_dir = self.active_panel.current_model().current_path
            self.clipboard_service.paste_as_move(target_dir, callback=self._execute_copy_move)

    def cmd_CopyPathOfFilesToClip(self) -> None:
        paths = self._get_selected_or_current_paths()
        if paths:
            dirpaths = [os.path.dirname(p) for p in paths]
            QApplication.clipboard().setText("\n".join(set(dirpaths)))

    def cmd_CopyPathNoSepOfFilesToClip(self) -> None:
        self.cmd_CopyPathOfFilesToClip()

    def cmd_CopyNetNamesToClip(self) -> None:
        pass

    def cmd_TargetEqualSource(self) -> None:
        source_path = self.active_panel.current_model().current_path
        self._opposite_panel().current_model().navigate_to(source_path)

    def cmd_LeftEqualRight(self) -> None:
        right_path = self.right_panel.current_model().current_path
        self.left_panel.current_model().navigate_to(right_path)

    def cmd_RightEqualLeft(self) -> None:
        left_path = self.left_panel.current_model().current_path
        self.right_panel.current_model().navigate_to(left_path)

    def cmd_SyncChangeDir(self, checked: bool) -> None:
        pass

    def cmd_TransferLeft(self) -> None:
        pass

    def cmd_TransferRight(self) -> None:
        pass

    def cmd_RunTerm(self, *, panel: FilePanel | None = None) -> None:
        target_panel = panel if panel is not None else self.active_panel
        model = target_panel.current_model() if target_panel else None
        if model is None:
            return
        path = model.current_path
        from ..platform.terminal import resolve_terminal_cwd
        cwd, hint_msg = resolve_terminal_cwd(path)
        if hint_msg:
            self._show_panel_message(hint_msg, 4000)
        terminal_tool = self._cfg.get("tools", "terminal", default="")
        command: list[str] = []
        if os.name == "posix":
            command = ["open", "-a", terminal_tool or "Terminal", cwd]
        elif os.name == "nt":
            command = [terminal_tool or "cmd.exe"]
        if command:
            self._launch_external(command, cwd)

    def cmd_ShellExecute(self, command: str) -> None:
        import shlex
        path = self.active_panel.current_model().current_path
        # C1-1 fix: parse command string into an argv list instead of using
        # shell=True, which would allow shell-metacharacter injection.
        try:
            cmd_list = shlex.split(command)
        except ValueError:
            cmd_list = [command]
        self._launch_external(cmd_list, path)

    def cmd_Exit(self) -> None:
        self.close()

    def cmd_Minimize(self) -> None:
        self.showMinimized()

    def cmd_ContextMenu(self) -> None:
        pass

    def cmd_ShowSysFiles(self, checked: bool | None = None) -> None:
        self._toggle_show_hidden(checked)

    def cmd_ShowHiddenFiles(self, checked: bool | None = None) -> None:
        self._toggle_show_hidden(checked)

    def cmd_MkDir(self, *args, **kwargs) -> None:
        return self.cmd_MakeDir(*args, **kwargs)

    def cmd_CalculateChecksum(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumCalc(*args, **kwargs)

    def cmd_CheckSumCalc(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumCalc(*args, **kwargs)

    def cmd_VerifyChecksum(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumVerify(*args, **kwargs)

    def cmd_CheckSumVerify(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumVerify(*args, **kwargs)

    def cmd_FullScreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def cmd_Drives(self) -> None:
        self.cmd_SrcOpenDrives()

    def cmd_ClearAll(self) -> None:
        self.cmd_MarkUnmarkAll()

    def cmd_HelpContents(self) -> None:
        self.cmd_HelpIndex()

    def cmd_FTPConnect(self) -> None:
        self.cmd_NetworkConnect()

    def cmd_FileDiff(self) -> None:
        self.cmd_CompareContents()

    def cmd_CompareFiles(self) -> None:
        self.cmd_CompareContents()

    def cmd_CompareByContent(self) -> None:
        self.cmd_CompareContents()

    def cmd_NextTabCtrl(self) -> None:
        self.cmd_NextTab()

    def cmd_PrevTabCtrl(self) -> None:
        self.cmd_PrevTab()

    def cmd_GoToFirst(self) -> None:
        self.cmd_GoToFirstEntry()

    def cmd_GoToLast(self) -> None:
        self.cmd_GoToLastEntry()

    def cmd_GoToHome(self) -> None:
        self.cmd_ChangeDirToHome()

    def cmd_GoToRoot(self) -> None:
        self.cmd_ChangeDirToRoot()

    def cmd_GoToParent(self) -> None:
        self.cmd_ChangeDirToParent()

    def cmd_ShowMainMenu(self, checked: bool) -> None:
        self.menuBar().setVisible(checked)

    def cmd_ShowButtonMenu(self) -> None:
        pass

    def cmd_RenameNoAsk(self) -> None:
        pass

    def cmd_RenameOnly(self) -> None:
        self.cmd_Rename()

    def cmd_EditNew(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        filename, ok = QInputDialog.getText(self, tr("New File"), tr("Enter filename:"))
        if ok and filename:
            filename = filename.strip()
            if not filename:
                return
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                filepath = join_vfs_uri(model.current_path, filename)
                if "://" in filepath[6:]:
                    self._open_new_vfs_editor(filepath, filename)
                    return
            else:
                filepath = os.path.join(model.current_path, filename)

            if os.path.isdir(filepath):
                QMessageBox.critical(self, tr("Error"), tr("A directory with that name already exists."))
                return

            if not os.path.exists(filepath):
                try:
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write("")
                except OSError as e:
                    QMessageBox.critical(self, tr("Error"), safe_tr("Could not create file: %s", str(e)))
                    return
                model.refresh()
                model.request_focus(filename)
            self._open_editor(filepath)

    def cmd_EditComment(self) -> None:
        """Edit a comment/description for the selected file (stored in descript.ion format)."""
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if not entry or entry.name == "..":
            return
        comment_file = Path(model.current_path) / "descript.ion"
        existing = ""
        if comment_file.exists():
            for line in comment_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith(entry.name + " ") or line.startswith('"' + entry.name + '" '):
                    existing = line.split(" ", 1)[-1].strip('"')
                    break
        new_comment, ok = QInputDialog.getText(self, tr("Edit Comment"), safe_tr("Comment for %s:", entry.name), text=existing)
        if not ok:
            return
        lines = []
        if comment_file.exists():
            lines = comment_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            found = False
            for i, line in enumerate(lines):
                if line.startswith(entry.name + " ") or line.startswith('"' + entry.name + '" '):
                    if new_comment:
                        lines[i] = f"{entry.name} \"{new_comment}\""
                    else:
                        lines.pop(i)
                    found = True
                    break
            if not found and new_comment:
                lines.append(f"{entry.name} \"{new_comment}\"")
        elif new_comment:
            lines.append(f"{entry.name} \"{new_comment}\"")
        if lines:
            comment_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        elif comment_file.exists():
            try:
                comment_file.unlink()
            except OSError:
                pass

    def cmd_CountDirContent(self) -> None:
        """Calculate occupied space for ALL directories in the active panel.

        Uses background threads so the UI stays responsive even for
        deeply nested directories.  Each directory's size appears
        independently as its worker finishes, while all dirs show
        "⏳…" until their worker completes.
        """
        model = self.active_panel.current_model()
        if not model:
            return

        # Cancel any previous calculation still in-flight
        prev = getattr(self, "_active_dir_calc", None)
        if prev is not None and hasattr(prev, "cancel"):
            prev.cancel()
            _safe_delete_later(prev)
        self._active_dir_calc = None

        from ..core.file_ops import _format_size
        from ..deep.dir_size_calc import DirSizeCalculator, DirSizeJob

        current_path = model.current_path

        self._dcs_files = 0
        self._dcs_dirs = 0
        self._dcs_size = 0
        jobs: list[DirSizeJob] = []

        # Map column index so we only emit dataChanged for the Size
        # column.  Emitting for all columns would trigger the view's
        # sort proxy to re-sort (and reset the scroll position).
        SZ = COL_IDX.get("size", 2)

        def _emit_size(row: int) -> None:
            """Emit dataChanged ONLY for the Size column of *row*."""
            model.dataChanged.emit(model.index(row, SZ), model.index(row, SZ))

        def _emit_size_all() -> None:
            """Emit dataChanged for the Size column of every row."""
            n = len(model.entries)
            if n:
                model.dataChanged.emit(model.index(0, SZ), model.index(n - 1, SZ))

        for i, entry in enumerate(model.entries):
            if entry.is_dir and entry.name != "..":
                entry.size = -2  # sentinel: "⏳…"
                jobs.append(DirSizeJob(row=i, path=entry.path))
            elif entry.name != "..":
                self._dcs_files += 1
                self._dcs_size += max(entry.size, 0)

        if not jobs:
            self._show_panel_message(tr("No directories to calculate"), 3000)
            return

        # Suppress QFileSystemWatcher refreshes while workers are
        # scanning directory trees (scanning touches file metadata
        # which triggers directoryChanged → model reset → scroll jump).
        model._calc_in_progress = True

        # QTableView.setSortingEnabled(True) wraps the model in a
        # QSortFilterProxyModel.  setSortingEnabled(False) does NOT
        # remove the proxy — it keeps re-sorting on every dataChanged.
        # Disable dynamic sorting on the proxy itself instead.
        view = self.active_panel.current_view()
        proxy = view.model() if view else None
        _proxy_was_dynamic = False
        if proxy is not None:
            try:
                _proxy_was_dynamic = proxy.dynamicSortFilter
                proxy.setDynamicSortFilter(False)
            except (AttributeError, RuntimeError):
                pass

        _emit_size_all()  # show all "⏳…" at once

        calc = DirSizeCalculator(max_workers=4, parent=self)

        def _on_dir_done(row: int, path: str, files: int, dirs: int, size: int) -> None:
            if model.current_path != current_path:
                return
            e = model.entry_at(row)
            expected = path
            if e is None or e.path != expected:
                # The model was reloaded/reordered while this job ran: the row
                # index is stale, so re-locate the entry by its path instead.
                row = next(
                    (i for i, cand in enumerate(model.entries) if cand.path == expected),
                    -1,
                )
                e = model.entry_at(row) if row >= 0 else None
            if e is not None:
                e.size = size
                _emit_size(row)
                self._dcs_files += files
                self._dcs_dirs += dirs
                self._dcs_size += size

        def _on_all_done() -> None:
            if model.current_path != current_path:
                return
            if self._dcs_size >= 0:
                msg = safe_tr(
                    "Files: %s, Dirs: %s, Size: %s (%s bytes)",
                    self._dcs_files,
                    self._dcs_dirs,
                    _format_size(self._dcs_size),
                    self._dcs_size,
                )
            else:
                msg = safe_tr(
                    "Files: %s, Dirs: %s, Size: ??? (???)",
                    self._dcs_files,
                    self._dcs_dirs,
                )
            self._show_panel_message(msg, 5000)
            _cleanup()

        def _on_path_changed(new_path: str) -> None:
            if new_path != current_path and not calc.is_cancelled:
                self._show_panel_message(tr("Calculation cancelled"), 2000)
                calc.cancel()
                for j in jobs:
                    e2 = model.entry_at(j.row)
                    if e2 is not None and e2.size == -2:
                        e2.size = -1
                        _emit_size(j.row)
                _cleanup()

        def _cleanup() -> None:
            model._calc_in_progress = False
            if proxy is not None and _proxy_was_dynamic:
                try:
                    proxy.setDynamicSortFilter(True)
                except (AttributeError, RuntimeError):
                    pass
            try:
                model.path_changed.disconnect(_on_path_changed)
            except (RuntimeError, TypeError):
                pass
            _safe_delete_later(calc)
            self._active_dir_calc = None

        calc.dir_completed.connect(_on_dir_done)
        calc.all_completed.connect(_on_all_done)
        model.path_changed.connect(_on_path_changed)

        calc.add_jobs(jobs)
        calc.start()
        self._active_dir_calc = calc

    def cmd_FileProperties(self) -> None:
        self.cmd_Properties()

    def cmd_FileLinker(self) -> None:
        self.cmd_Combine()

    def cmd_FileSpliter(self) -> None:
        self.cmd_Split()

    def cmd_ExtractFiles(self) -> None:
        self.cmd_Extract()

    def cmd_PackFiles(self) -> None:
        self.cmd_Pack()

    def cmd_TestArchive(self) -> None:
        """Test the integrity of the selected archive file."""
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if not entry or entry.name == ".." or entry.is_dir:
            return
        try:
            driver_cls = None
            from ..core.archive_drivers import get_driver
            driver_cls = get_driver(entry.path)
            driver = driver_cls(entry.path, "r")
            ok = driver.test_integrity()
            driver.close()
            if ok:
                log_operation(
                    f"Test file integrity {entry.path}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.SUCCESS,
                )
                QMessageBox.information(self, tr("Test Archive"), safe_tr("Archive test passed for:\n%s", entry.name))
            else:
                log_operation(
                    f"Test file integrity {entry.path}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.ERROR,
                )
                QMessageBox.warning(self, tr("Test Archive"), safe_tr("Archive test FAILED for:\n%s", entry.name))
        except Exception as e:
            log_operation(
                f"Test file integrity {entry.path}: {e}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            QMessageBox.warning(self, tr("Test Archive"), safe_tr("Cannot test archive:\n%s\n\n%s", entry.name, str(e)))

    def _get_panel_selected_files(self, panel: FilePanel | None) -> list[str]:
        """Get list of selected non-directory file paths in panel."""
        if not panel:
            return []
        model = panel.current_model()
        if not model:
            return []
        return [e.path for e in model.selected_entries() if not e.is_dir and e.name != ".."]

    def _get_panel_cursor_file(self, panel: FilePanel | None) -> str | None:
        """Get the file path under cursor in panel, if it is a non-directory file."""
        if not panel:
            return None
        model = panel.current_model()
        view = panel.current_view()
        if not model or not view:
            return None
        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)
            if entry and not entry.is_dir and entry.name != "..":
                return entry.path
        return None
