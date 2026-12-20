"""
File commands: make dir, rename, links, selection, clipboard and related ``cm_*`` handlers.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QPoint, QThread, Signal
from PySide6.QtGui import QAction
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QLineEdit,
    QMessageBox,
    QDialog,
    QInputDialog,
    QApplication,
    QFileDialog,
    QWidget,
)

from ..core.theme_manager import ThemeManager
from ..core.i18n import tr, safe_tr
from ..core.config import Config
from ..core.fs_loaders import archive_vfs_uri, is_archive_vfs_path
from ..core.fs_model import NUM_COLS, COL_IDX, FileEntry, FileSystemModel
from ..core.file_ops import CopyMoveWorker, make_directory, rename_file
from ..core.operation_log import LogCategory, LogStatus, log_operation
from ..utils.qt_utils import delete_thread_when_finished
from ..utils.qmessagebox_patch import get_text_sheet
from .file_panel import FilePanel
from .main_window_support import _safe_delete_later

logger = logging.getLogger(__name__)



def transfer_target(model: FileSystemModel, entry: FileEntry | None) -> tuple[str, str]:
    """Resolve where the opposite panel opens the focused *entry* (DC ``DoTransferPath``).

    Returns ``(path, focus_name)``; ``focus_name`` is the entry to put the cursor on
    in *path* (empty when nothing needs focusing).
    """
    current = model.current_path
    if entry is None:
        return current, ""
    if entry.name == "..":
        parent = model.parent_target()
        return (parent[0], "") if parent else (current, "")
    if entry.is_dir:
        return entry.path, ""
    archive_uri = archive_vfs_uri(entry.path)
    if archive_uri:
        return archive_uri, ""
    if model.is_search_results or model.is_semantic_results:
        return os.path.dirname(entry.path) or current, entry.name
    return current, entry.name

class _ArchiveTestWorker(QThread):
    """Background worker testing archive integrity with guaranteed handle cleanup."""

    finished_signal = Signal(bool, str)

    def __init__(self, driver_cls: type, archive_path: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._driver_cls = driver_cls
        self._archive_path = archive_path
        self.ok: bool = False
        self.error_msg: str = ""
        self.cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        driver = None
        try:
            driver = self._driver_cls(self._archive_path, "r")
            if self.cancelled or self.isInterruptionRequested():
                return
            ok = bool(driver.test_integrity())
            if not self.cancelled and not self.isInterruptionRequested():
                self.ok = ok
                self.finished_signal.emit(ok, "")
        except Exception as exc:
            if not self.cancelled and not self.isInterruptionRequested():
                self.error_msg = str(exc)
                self.finished_signal.emit(False, self.error_msg)
        finally:
            if driver is not None:
                try:
                    driver.close()
                except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                    logger.debug("Failed to close archive driver: %s", exc)


def _parse_descript_ion_line(line: str) -> tuple[str, str]:
    """Parse a single ``descript.ion`` line into ``(filename, comment)``."""
    if line.startswith('"'):
        end_quote = line.find('"', 1)
        if end_quote > 1:
            name = line[1:end_quote]
            rest = line[end_quote + 1 :].lstrip(" ")
            if len(rest) >= 2 and rest.startswith('"') and rest.endswith('"'):
                rest = rest[1:-1]
            return name, rest
    name, sep, rest = line.partition(" ")
    if not sep:
        return name, ""
    if len(rest) >= 2 and rest.startswith('"') and rest.endswith('"'):
        rest = rest[1:-1]
    return name, rest


def _format_descript_ion_line(name: str, comment: str) -> str:
    """Format a filename and comment into a safe single-line ``descript.ion`` entry."""
    clean_comment = comment.replace("\r", " ").replace("\n", " ").strip()
    quoted_name = f'"{name}"' if " " in name else name
    return f"{quoted_name} {clean_comment}"


class FileCommandsMixin:
    """File commands: make dir, rename, links, selection, clipboard and related ``cm_*`` handlers. Mixed into ``MainWindow``."""

    def cmd_MakeDir(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        name, ok = get_text_sheet(self, tr("Create Directory"), tr("Enter folder name:"))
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
            # A manual refresh shows the full listing again (issue #254);
            # watcher refreshes call model.refresh() directly and keep it.
            self.active_panel.clear_quick_filter()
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
        self._apply_viewer_editor_settings()

    def _apply_viewer_editor_settings(self) -> None:
        """Push Viewer/Editor option changes into open viewers, editors and Quick View."""
        from .quick_view_panel import QuickViewContainer
        from .universal_viewer.dialog import UniversalViewerDialog

        panels: list[QWidget] = []
        for viewer in list(getattr(self, "_open_viewers", ())):
            if shiboken_is_valid(viewer) and isinstance(viewer, UniversalViewerDialog):
                panels += [viewer.stack.widget(i) for i in range(viewer.stack.count())]
        for container in self.findChildren(QuickViewContainer):
            if container._current_viewer_panel is not None:
                panels.append(container._current_viewer_panel)
        for panel in panels:
            apply = getattr(panel, "apply_viewer_settings", None)
            if callable(apply):
                apply()

        for editor in list(getattr(self, "_open_editors", ())):
            code_editor = getattr(editor, "code_editor", None) if shiboken_is_valid(editor) else None
            if code_editor is not None:
                code_editor.apply_editor_settings()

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
        """Copy the network URLs (smb://, nfs://, sftp://...) of the selected files to the clipboard."""
        from ..core.net_names import network_names

        paths = self._get_selected_or_current_paths()
        if not paths:
            return
        names = network_names(paths)
        if not names:
            self._show_panel_message(tr("The selected files are not on a network share."), 4000)
            return
        QApplication.clipboard().setText("\n".join(names))
        if len(names) < len(paths):
            self._show_panel_message(tr("Files on local disks were left out."), 4000)

    def cmd_TargetEqualSource(self) -> None:
        source_model = self.active_panel.current_model()
        target_model = self._opposite_panel().current_model()
        path, focus_name = source_model.current_path, ""
        if Config().get("view", "open_focused_in_opposite_panel", default=False):
            path, focus_name = transfer_target(source_model, self._focused_entry(self.active_panel))
        if focus_name and path != target_model.current_path:
            target_model.request_focus(focus_name)
        target_model.navigate_to(path)

    @staticmethod
    def _focused_entry(panel: FilePanel) -> FileEntry | None:
        model, view = panel.current_model(), panel.current_view()
        row = view.currentIndex().row() if view else -1
        return model.entry_at(row) if row >= 0 else model.get_active_entry()

    def cmd_LeftEqualRight(self) -> None:
        right_path = self.right_panel.current_model().current_path
        self.left_panel.current_model().navigate_to(right_path)

    def cmd_RightEqualLeft(self) -> None:
        left_path = self.left_panel.current_model().current_path
        self.right_panel.current_model().navigate_to(left_path)

    def cmd_SyncChangeDir(self, checked: bool | None = None) -> None:
        """Toggle synchronous navigation: the other panel follows into subfolders and back up.

        Like DC, the link breaks (and the command turns off) as soon as the panels can no
        longer mirror each other: a jump elsewhere, a missing folder or a non-local path.
        """
        enabled = not self._sync_change_dir_path if checked is None else bool(checked)
        path = self.active_panel.current_model().current_path if enabled and self.active_panel else ""
        if enabled and not self._is_local_dir(path):
            enabled = False
            self._show_panel_message(tr("Synchronous navigation works only between local folders."), 4000)
        self._set_sync_change_dir(os.path.normpath(path) if enabled else "")
        if enabled:
            self._show_panel_message(tr("Synchronous navigation is on."), 3000)

    @staticmethod
    def _is_local_dir(path: str) -> bool:
        return bool(path) and "://" not in path and os.path.isdir(path)

    _sync_change_dir_path = ""

    def _set_sync_change_dir(self, path: str) -> None:
        self._sync_change_dir_path = path
        self._sync_cmd_actions_checked("cm_SyncChangeDir", bool(path))

    def _on_panel_path_for_sync(self, panel: FilePanel, path: str) -> None:
        """Mirror a directory change of the active panel in the other panel (DC FileViewAfterChangePath)."""
        current = self._sync_change_dir_path
        if not current or panel is not self.active_panel or not path:
            return
        new = os.path.normpath(path)
        if new == current:
            return
        other = self._opposite_panel()
        other_model = other.current_model() if other else None
        other_path = other_model.current_path if other_model else ""
        target = ""
        if self._is_local_dir(new) and self._is_local_dir(other_path):
            if os.path.dirname(new) == current:
                target = os.path.join(other_path, os.path.basename(new))
            elif new == os.path.dirname(current):
                target = os.path.dirname(os.path.normpath(other_path))
        if not target or not os.path.isdir(target) or os.path.normpath(target) == os.path.normpath(other_path):
            self._set_sync_change_dir("")
            self._show_panel_message(tr("Synchronous navigation is off: the panels no longer match."), 4000)
            return
        self._sync_change_dir_path = new
        other_model.navigate_to(target)

    def _transfer_path(self, source: FilePanel, target: FilePanel) -> None:
        """Open in *target* the folder under the cursor of *source*, or *source*'s folder (DC DoTransferPath)."""
        target_model = target.current_model() if target else None
        source_model = source.current_model() if source else None
        if target_model is None or source_model is None:
            return
        if source is self.active_panel:
            path, focus_name = transfer_target(source_model, self._focused_entry(source))
        else:
            path, focus_name = source_model.current_path, ""
        if focus_name and path != target_model.current_path:
            target_model.request_focus(focus_name)
        target_model.navigate_to(path)

    def cmd_TransferLeft(self) -> None:
        """Show in the left panel what is under the cursor in the right panel (or the right panel's folder)."""
        self._transfer_path(self.right_panel, self.left_panel)

    def cmd_TransferRight(self) -> None:
        """Show in the right panel what is under the cursor in the left panel (or the left panel's folder)."""
        self._transfer_path(self.left_panel, self.right_panel)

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
        if sys.platform.startswith("linux"):
            from ..platform.terminal import open_linux_terminal
            if not open_linux_terminal(cwd, terminal_tool):
                self._show_panel_message(
                    tr("No terminal emulator was found on this system."), 6000
                )
            return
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
        """Open the file context menu at the entry under the cursor (keyboard access to the right-click menu)."""
        panel = self.active_panel
        view = panel.current_view() if panel else None
        model = panel.current_model() if panel else None
        if view is None or model is None:
            return
        index = view.currentIndex()
        viewport = view.viewport()
        if index.isValid():
            rect = view.visualRect(index)
            local = QPoint(rect.left() + rect.height(), rect.bottom())
        else:
            local = viewport.rect().center()
        entry = model.entry_at(index.row()) if index.isValid() else None
        background = (entry is None or entry.name == "..") and not model.selected_entries()
        self.show_context_menu(viewport.mapToGlobal(local), panel, background=background)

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

    def cmd_ShowButtonMenu(self, *params: str) -> None:
        """Show or hide the toolbar (``toolbar=on|off``), or with ``treeview=on`` pick a button from a menu."""
        from ..core.command_params import bool_value, param_value

        if bool_value(param_value(params, "treeview")):
            self._show_toolbar_button_menu()
            return
        wanted = bool_value(param_value(params, "toolbar"))
        self.cmd_VisButtonbar(self.main_toolbar.isHidden() if wanted is None else wanted)

    def _toolbar_button_actions(self) -> list[QAction]:
        """The main toolbar's buttons in order, including the ones in the overflow menu."""
        overflow = getattr(self, "_toolbar_overflow", None)
        chevron = overflow.chevron_action if overflow is not None else None
        actions = [
            a for a in self.main_toolbar.actions()
            if a is not chevron and not a.property("toolbar_aux") and not a.property("toolbar_spacer")
        ]
        if overflow is not None:
            actions += [item.action for item in overflow.hidden_items() if item.action is not None]
        return actions

    def _show_toolbar_button_menu(self) -> None:
        # Local import: tests patch atbcmder.ui.main_window.QMenu, so mixins keep it out of module scope.
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        for action in self._toolbar_button_actions():
            if action.isSeparator():
                menu.addSeparator()
            elif action.isVisible() and (action.text() or action.menu()):
                menu.addAction(action)
        if menu.isEmpty():
            menu.deleteLater()
            return
        menu.exec(self.mapToGlobal(self.rect().center()))
        menu.deleteLater()

    def cmd_RenameOnly(self) -> None:
        self.cmd_Rename()

    def cmd_EditNew(self) -> None:
        """Shift+F4 (and F4 on ".."): ask for a file name, create it if needed, and edit it."""
        model = self.active_panel.current_model()
        if not model:
            return
        cur_path = getattr(model, "current_path", "") or ""
        if cur_path.startswith("search://"):
            QMessageBox.warning(
                self,
                tr("Warning"),
                tr("Cannot create a file in search results. Open a real folder first."),
            )
            return
        if is_archive_vfs_path(cur_path):
            QMessageBox.warning(
                self,
                tr("Warning"),
                tr("Files cannot be created inside an archive. Extract it to a folder first."),
            )
            return

        filename, ok = QInputDialog.getText(self, tr("New File"), tr("Enter filename:"))
        filename = filename.strip() if ok and filename else ""
        if not filename:
            return

        if cur_path.startswith("vfs://"):
            from atbcmder.vfs.vfs_manager import join_vfs_uri
            # The remote file is created when the editor first saves.
            self._open_new_vfs_editor(join_vfs_uri(cur_path, filename), filename)
            return

        filepath = os.path.join(cur_path, filename)
        if os.path.isdir(filepath):
            QMessageBox.critical(self, tr("Error"), tr("A directory with that name already exists."))
            return
        if os.path.islink(filepath) and not os.path.exists(filepath):
            QMessageBox.critical(self, tr("Error"), safe_tr("Could not create file: %s", filepath))
            return

        if not os.path.exists(filepath):
            try:
                with open(filepath, "x", encoding="utf-8"):
                    pass
            except FileExistsError:
                pass  # created concurrently: just open it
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

        cur_path = getattr(model, "current_path", "") or ""
        entry_path = getattr(entry, "path", "") or ""
        if (
            not cur_path
            or cur_path.startswith(("vfs://", "search://"))
            or "://" in cur_path
            or "://" in entry_path
        ):
            QMessageBox.warning(
                self,
                tr("Warning"),
                tr("Comments can only be edited for files on a local disk."),
            )
            return

        base_dir = Path(entry_path).parent if getattr(model, "flat_view", False) and entry_path else Path(cur_path)
        comment_file = base_dir / "descript.ion"
        if os.path.islink(comment_file) or comment_file.is_dir():
            QMessageBox.warning(
                self,
                tr("Edit Comment"),
                safe_tr("Failed to save file '%s':\n%s", str(comment_file), tr("Contains symbolic link")),
            )
            return

        existing = ""
        lines: list[str] = []
        if comment_file.exists():
            try:
                lines = comment_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError as exc:
                QMessageBox.critical(
                    self,
                    tr("Edit Comment"),
                    safe_tr("Could not read file:\n%s", str(exc)),
                )
                return
            for line in lines:
                parsed_name, parsed_comment = _parse_descript_ion_line(line)
                if parsed_name == entry.name:
                    existing = parsed_comment
                    break

        new_comment, ok = QInputDialog.getText(
            self,
            tr("Edit Comment"),
            safe_tr("Comment for %s:", entry.name),
            text=existing,
        )
        if not ok:
            return

        sanitized_comment = new_comment.replace("\r", " ").replace("\n", " ").strip()
        if os.path.islink(comment_file) or comment_file.is_dir():
            QMessageBox.warning(
                self,
                tr("Edit Comment"),
                safe_tr("Failed to save file '%s':\n%s", str(comment_file), tr("Contains symbolic link")),
            )
            return

        found = False
        for i, line in enumerate(lines):
            parsed_name, _ = _parse_descript_ion_line(line)
            if parsed_name == entry.name:
                if sanitized_comment:
                    lines[i] = _format_descript_ion_line(entry.name, sanitized_comment)
                else:
                    lines.pop(i)
                found = True
                break
        if not found and sanitized_comment:
            lines.append(_format_descript_ion_line(entry.name, sanitized_comment))

        try:
            if lines:
                comment_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            elif comment_file.exists():
                comment_file.unlink()
        except OSError as exc:
            QMessageBox.critical(
                self,
                tr("Edit Comment"),
                safe_tr("Failed to save file '%s':\n%s", str(comment_file), str(exc)),
            )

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
        """Test the integrity of the selected archive file in a cancellable worker thread."""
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
        if entry.path.startswith(("vfs://", "search://")) or "://" in entry.path:
            QMessageBox.warning(
                self,
                tr("Test Archive"),
                safe_tr("Cannot test archive:\n%s\n\n%s", entry.name, safe_tr("Invalid VFS path: %s", entry.path)),
            )
            return

        try:
            from ..core.archive_drivers import get_driver
            driver_cls = get_driver(entry.path)
        except Exception as e:
            log_operation(
                f"Test file integrity {entry.path}: {e}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            QMessageBox.warning(self, tr("Test Archive"), safe_tr("Cannot test archive:\n%s\n\n%s", entry.name, str(e)))
            return

        from .dialogs import FileOpProgressDialog
        parent_widget = self if isinstance(self, QWidget) else None
        dlg = FileOpProgressDialog(tr("Test Archive"), parent_widget)
        dlg.file_label.setText(entry.name)
        dlg.progress_bar.setRange(0, 0)
        dlg.speed_label.setVisible(False)
        dlg.eta_label.setVisible(False)
        dlg.pause_btn.setVisible(False)
        dlg.bg_btn.setVisible(False)

        worker = _ArchiveTestWorker(driver_cls, entry.path)
        loop = QEventLoop(parent_widget)
        done = {"finished": False}

        def _on_done(*_args: object) -> None:
            done["finished"] = True
            loop.quit()

        def _on_cancel() -> None:
            worker.cancel()
            loop.quit()

        worker.finished_signal.connect(_on_done)
        dlg.cancel_requested.connect(_on_cancel)
        dlg.rejected.connect(_on_cancel)

        dlg.show()
        finished = False
        try:
            if not worker.cancelled:
                worker.start()
                if not worker.cancelled and not done["finished"] and not worker.isFinished():
                    loop.exec()
        finally:
            for sig, slot in ((dlg.cancel_requested, _on_cancel), (dlg.rejected, _on_cancel)):
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
            dlg.close()
            _safe_delete_later(dlg)
            if done["finished"] or worker.isFinished():
                finished = worker.wait(5000)
            if finished:
                _safe_delete_later(worker)
            else:
                worker.cancel()
                delete_thread_when_finished(worker)

        if worker.cancelled:
            return
        if worker.error_msg:
            log_operation(
                f"Test file integrity {entry.path}: {worker.error_msg}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            QMessageBox.warning(
                self,
                tr("Test Archive"),
                safe_tr("Cannot test archive:\n%s\n\n%s", entry.name, worker.error_msg),
            )
        elif worker.ok:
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
