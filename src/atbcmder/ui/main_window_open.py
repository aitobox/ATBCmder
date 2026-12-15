"""
Opening files: viewers, editors, external-app fallbacks, VFS temp files and Spotlight.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os
import weakref
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QEventLoop, QObject, QThread, Qt, QUrl, Signal
from PySide6.QtWidgets import QMessageBox, QInputDialog, QApplication, QWidget

from ..core.fs_loaders import is_archive_vfs_path
from ..core.i18n import tr, safe_tr
from ..core.memory_reclaim import ReclaimReason, get_memory_reclaim_coordinator
from ..core.operation_log import LogCategory, LogStatus, write_log
from ..core.vfs_temp import discard_vfs_temp
from ..utils.qt_utils import delete_thread_when_finished
from .main_window_support import _MACOS_AVAILABLE, _safe_delete_later

if _MACOS_AVAILABLE:  # defined only when the macOS integration imported
    from .main_window_support import _spotlight_search

if TYPE_CHECKING:
    from .main_window import EditorWindow

# Keep the logger name these methods had inside ``main_window``.
logger = logging.getLogger("atbcmder.ui.main_window")


class _SpotlightSearchWorker(QThread):
    """Background worker executing Spotlight search without blocking the GUI."""

    finished_signal = Signal(list)

    def __init__(self, query: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._query = query
        self.results: list[str] = []
        self.cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        results: list[str] = []
        try:
            if not self.cancelled and not self.isInterruptionRequested():
                results = list(_spotlight_search(self._query))
        except Exception as exc:
            logger.debug("Spotlight search failed: %s", exc)
            results = []
        if not self.cancelled and not self.isInterruptionRequested():
            self.results = results
            self.finished_signal.emit(results)


class OpenFilesMixin:
    """Opening files: viewers, editors, external-app fallbacks, VFS temp files and Spotlight. Mixed into ``MainWindow``."""

    # ------------------------------------------------------------------
    # Command Implementations
    # ------------------------------------------------------------------

    def cmd_Execute(self) -> None:
        """Executes the selected file(s) using the default OS application."""
        from PySide6.QtGui import QDesktopServices
        model = self.active_panel.current_model()
        if not model:
            return
        selected = model.selected_entries()
        if not selected:
            view = self.active_panel.current_view()
            if view:
                row = view.currentIndex().row()
                if row >= 0:
                    entry = model.entry_at(row)
                    if entry and entry.name != "..":
                        selected = [entry]
        for entry in selected:
            if not entry.is_dir:
                if entry.path.startswith("search://"):
                    continue
                if entry.path.startswith("vfs://") or "://" in entry.path:
                    work_dir = entry.path.rstrip("/").rpartition("/")[0]
                    write_log(
                        f"Launch external: Filename={entry.path} / Param= / WorkDir={work_dir}",
                        categories=[LogCategory.COMMAND_LINE_EXECUTION],
                        status=LogStatus.INFORMATION,
                        respect_status_filter=False,
                    )
                    if entry.path.startswith("vfs://") and "://" in entry.path[6:]:
                        self._open_vfs_file(entry.path)
                        result = "Success!"
                    else:
                        from atbcmder.core.fs_model import FileEntry
                        from .drag_helper import DragPayloadHelper

                        parent_widget = self if isinstance(self, QWidget) else None
                        local_paths = DragPayloadHelper.resolve_local_paths(
                            [
                                FileEntry.virtual(
                                    name=entry.name,
                                    is_dir=False,
                                    size=max(0, getattr(entry, "size", 0)),
                                    mtime=getattr(entry, "mtime", 0.0),
                                    path=entry.path,
                                )
                            ],
                            parent_widget=parent_widget,
                        )
                        if local_paths:
                            success = QDesktopServices.openUrl(QUrl.fromLocalFile(local_paths[0]))
                            result = "Success!" if success else "Failed!"
                        else:
                            result = "Failed!"
                    write_log(
                        f"Result external: Result={result} / Filename={entry.path} / Param= / WorkDir={work_dir}",
                        categories=[LogCategory.COMMAND_LINE_EXECUTION],
                        status=LogStatus.INFORMATION,
                        respect_status_filter=False,
                    )
                    continue

                work_dir = os.path.dirname(entry.path)
                write_log(
                    f"Launch external: Filename={entry.path} / Param= / WorkDir={work_dir}",
                    categories=[LogCategory.COMMAND_LINE_EXECUTION],
                    status=LogStatus.INFORMATION,
                    respect_status_filter=False,
                )
                success = QDesktopServices.openUrl(QUrl.fromLocalFile(entry.path))
                result = "Success!" if success else "Failed!"
                write_log(
                    f"Result external: Result={result} / Filename={entry.path} / Param= / WorkDir={work_dir}",
                    categories=[LogCategory.COMMAND_LINE_EXECUTION],
                    status=LogStatus.INFORMATION,
                    respect_status_filter=False,
                )

    def _show_viewer(self, viewer: QWidget) -> None:
        """Own a newly created, disposable viewer until its accepted close."""
        reclaimer = get_memory_reclaim_coordinator(QApplication.instance())
        # Removing Python tracking alone leaves a parent-owned Qt window alive,
        # including its native backing store. Reusable viewers bypass this helper.
        viewer.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        viewer._reclaim_managed_by_host = True
        # Prune already-closed or deleted windows
        valid_viewers = []
        for v in self._open_viewers:
            try:
                if v.isVisible():
                    valid_viewers.append(v)
            except RuntimeError as exc:
                logger.debug("Pruned closed viewer widget (C++ object deleted): %s", exc)
        self._open_viewers = valid_viewers
        self._open_viewers.append(viewer)
        viewer_ref = weakref.ref(viewer)
        self_ref = weakref.ref(self)

        def _on_viewer_closed() -> None:
            owner = self_ref()
            v = viewer_ref()
            if v is not None:
                if owner is not None and v in owner._open_viewers:
                    owner._open_viewers.remove(v)
                _safe_delete_later(v)
            reclaimer.request_reclaim(ReclaimReason.VIEWER_CLOSED)

        if hasattr(viewer, "closed"):
            viewer.closed.connect(_on_viewer_closed, Qt.ConnectionType.SingleShotConnection)
        viewer.show()
        viewer.raise_()
        viewer.activateWindow()
        current = viewer.stack.currentWidget() if hasattr(viewer, "stack") else None
        if current:
            if hasattr(current, "code_viewer"):
                current.code_viewer.setFocus()
            elif hasattr(current, "browser"):
                current.browser.setFocus()
            else:
                current.setFocus()

    def _show_editor(self, editor: EditorWindow) -> None:
        """Show a non-modal editor window and track it so GC doesn't destroy it.

        Closed windows are pruned from the list immediately upon closing or each time
        a new editor opens, keeping memory usage bounded.
        """
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        reclaimer = get_memory_reclaim_coordinator(QApplication.instance())
        valid_editors = []
        for e in self._open_editors:
            try:
                if e.isVisible():
                    valid_editors.append(e)
            except RuntimeError as exc:
                logger.debug("Pruned closed editor widget (C++ object deleted): %s", exc)
        self._open_editors = valid_editors
        self._open_editors.append(editor)
        editor_ref = weakref.ref(editor)
        self_ref = weakref.ref(self)

        def _on_editor_closed() -> None:
            owner = self_ref()
            e = editor_ref()
            if e is not None:
                if owner is not None and e in owner._open_editors:
                    owner._open_editors.remove(e)
                _safe_delete_later(e)
            reclaimer.request_reclaim(ReclaimReason.EDITOR_CLOSED)

        if hasattr(editor, "closed"):
            editor.closed.connect(_on_editor_closed, Qt.ConnectionType.SingleShotConnection)
        editor.show()
        editor.raise_()
        editor.activateWindow()
        if hasattr(editor, "code_editor"):
            editor.code_editor.setFocus()

    def _on_editor_file_saved(self, path: str = "") -> None:
        """Called when an EditorWindow saves a file."""
        if hasattr(self, "left_panel") and self.left_panel.current_model():
            self.left_panel.current_model().refresh()
        if hasattr(self, "right_panel") and self.right_panel.current_model():
            self.right_panel.current_model().refresh()

    def _local_copy_for_external_app(self, filepath: str, mode: str) -> str | None:
        """Local path an external app can open for *filepath*; VFS files get a tracked temp copy.

        Archive members are extracted read-only. A network file opened for
        editing is watched so saving it in the external app offers an upload.
        """
        if not filepath.startswith("vfs://"):
            return filepath
        if is_archive_vfs_path(filepath):
            local_path = self._extract_archive_vfs_temp(filepath)
            if local_path and mode == "edit":
                try:
                    os.chmod(local_path, 0o444)
                except OSError:  # best effort; the copy is discarded anyway
                    pass
                self._show_panel_message(
                    tr("Files inside an archive are read-only. Extract the file to edit it."), 5000
                )
        else:
            local_path = self._download_vfs_temp(filepath)
            if local_path and mode == "edit":
                self._watch_external_vfs_edit(filepath, local_path)
        if local_path:
            self._track_external_vfs_temp(local_path)
        return local_path

    def _watch_external_vfs_edit(self, vfs_path: str, local_path: str) -> None:
        """Offer to upload *local_path* back to *vfs_path* whenever an external editor saves it."""
        from PySide6.QtCore import QFileSystemWatcher
        watcher = getattr(self, "_external_edit_watcher", None)
        if watcher is None:
            watcher = QFileSystemWatcher(self)
            watcher.fileChanged.connect(self._on_external_vfs_temp_changed)
            self._external_edit_watcher = watcher
            self._external_edit_targets: dict[str, str] = {}
            self._external_edit_pending: set[str] = set()
        self._external_edit_targets[local_path] = vfs_path
        watcher.addPath(local_path)

    def _on_external_vfs_temp_changed(self, local_path: str) -> None:
        # Editors often save by replacing the file, which drops it from the watcher.
        # Debounce so one save that touches the file several times prompts once.
        if local_path in self._external_edit_pending:
            return
        self._external_edit_pending.add(local_path)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(500, lambda: self._prompt_external_vfs_upload(local_path))

    def _prompt_external_vfs_upload(self, local_path: str) -> None:
        self._external_edit_pending.discard(local_path)
        vfs_path = self._external_edit_targets.get(local_path)
        if vfs_path is None or not os.path.exists(local_path):
            return
        watcher = self._external_edit_watcher
        if local_path not in watcher.files():
            watcher.addPath(local_path)
        res = QMessageBox.question(
            self,
            tr("Upload Changes?"),
            safe_tr(
                "'%(name)s' was changed in an external application.\n\nUpload it back to %(remote)s?",
                {"name": os.path.basename(local_path), "remote": vfs_path},
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if res == QMessageBox.StandardButton.Yes and self._upload_vfs_temp(vfs_path, local_path):
            self._on_editor_file_saved(vfs_path)

    def _launch_associated_action(self, action: Any, filepath: str, mode: str = "view") -> bool:
        """Launch an associated external action for a file, handling VFS files if needed."""
        import subprocess
        from atbcmder.core.file_associations import substitute_tokens

        local_path = self._local_copy_for_external_app(filepath, mode)
        if not local_path:
            return False

        def _cleanup() -> None:
            if local_path == filepath:
                return
            self._external_vfs_temps.discard(local_path)
            targets = getattr(self, "_external_edit_targets", None)
            if targets is not None and targets.pop(local_path, None) is not None:
                self._external_edit_watcher.removePath(local_path)
            discard_vfs_temp(local_path)
        temp_cleanup = _cleanup

        cmd = substitute_tokens(action.command, local_path)
        try:
            proc = subprocess.Popen(
                cmd,
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # Check if process died immediately with an error (e.g. invalid app path)
            try:
                ret = proc.wait(timeout=0.15)
                if ret != 0:
                    QMessageBox.warning(
                        self,
                        tr("Launch Failed"),
                        safe_tr("Failed to launch %s. The application may have been moved or deleted.", action.label or cmd),
                    )
                    if temp_cleanup:
                        temp_cleanup()
                    return False
            except subprocess.TimeoutExpired:
                pass

            return True
        except (OSError, subprocess.SubprocessError) as e:
            logger.warning("Failed to launch associated action: %s", e)
            QMessageBox.warning(
                self,
                tr("Launch Failed"),
                safe_tr("Failed to launch %s. The application may have been moved or deleted.", action.label or cmd),
            )
            if temp_cleanup:
                temp_cleanup()
            return False

    def _try_external_app_fallback(self, filepath: str, mode: str = "view") -> bool:
        """Try to open *filepath* with an external app when no built-in handler exists.

        Shows a dialog asking the user whether to use the discovered external app,
        with an option to remember the choice. Falls back to hex mode if no app
        is found or the user declines.
        """
        import os
        from atbcmder.core.file_associations import AssociationManager
        from atbcmder.core.external_app_finder import (
            ExternalAppInfo,
            find_external_app,
            launch_external_app,
        )
        from atbcmder.ui.external_app_dialog import (
            ExternalAppChoice,
            ExternalAppDialog,
            NoExternalAppDialog,
        )

        ext = os.path.splitext(filepath)[1].lower()

        # Handle VFS: download/extract to a temporary location for external app access
        local_filepath = self._local_copy_for_external_app(filepath, mode)
        if not local_filepath:
            return False

        # 1. Check for a previously remembered or configured external app choice
        assoc_mgr = AssociationManager()
        remembered = assoc_mgr.get_remembered_app(filepath, mode)
        if remembered:
            if self._launch_associated_action(remembered, local_filepath, mode=mode):
                return True
            # If launch failed, fall through to re-discover/ask user

        # 2. Try to find an external application
        app = find_external_app(local_filepath, for_editing=(mode == "edit"))

        if app:
            # 3a. Found an app — show the choice dialog
            dlg = ExternalAppDialog(
                filepath=local_filepath,
                app_name=app.name,
                app_path=app.path,
                mode=mode,
                parent=self,
            )
            dlg.exec()

            if dlg.choice == ExternalAppChoice.OPEN_EXTERNAL:
                final_name = dlg.selected_app_name
                final_path = dlg.selected_app_path
                final_args = app.args if final_path == app.path else ()
                if dlg.remember and ext:
                    assoc_mgr.remember_external_app(
                        extension=ext,
                        app_name=final_name,
                        app_path=final_path,
                        mode=mode,
                        app_args=final_args,
                    )
                final_app = ExternalAppInfo(name=final_name, path=final_path, args=final_args)
                if not launch_external_app(final_app, local_filepath):
                    QMessageBox.warning(
                        self,
                        tr("Launch Failed"),
                        safe_tr("Failed to launch %s. The application may have been moved or deleted.", final_name),
                    )
                return True

            elif dlg.choice == ExternalAppChoice.OPEN_TEXT:
                self._open_text_fallback(local_filepath, mode)
                return True
            elif dlg.choice == ExternalAppChoice.OPEN_HEX:
                self._open_hex_fallback(local_filepath, mode)
                return True
            else:
                return True
        else:
            # 3b. No external app found — offer browse / hex mode
            dlg = NoExternalAppDialog(filepath=local_filepath, mode=mode, parent=self)
            dlg.exec()

            if dlg.choice == ExternalAppChoice.OPEN_CUSTOM:
                final_name = dlg.selected_app_name
                final_path = dlg.selected_app_path
                if dlg.remember and ext:
                    assoc_mgr.remember_external_app(
                        extension=ext,
                        app_name=final_name,
                        app_path=final_path,
                        mode=mode,
                    )
                final_app = ExternalAppInfo(name=final_name, path=final_path)
                if not launch_external_app(final_app, local_filepath):
                    QMessageBox.warning(
                        self,
                        tr("Launch Failed"),
                        safe_tr("Failed to launch %s. The application may have been moved or deleted.", final_name),
                    )
            elif dlg.choice == ExternalAppChoice.OPEN_TEXT:
                self._open_text_fallback(local_filepath, mode)
            elif dlg.choice == ExternalAppChoice.OPEN_HEX:
                self._open_hex_fallback(local_filepath, mode)
            return True

    def cmd_SpotlightSearch(self) -> None:
        """Run a macOS Spotlight search via mdfind and navigate to results.

        Opens an input dialog for the query string, runs Spotlight in the
        background via :func:`atbcmder.platform.macos.spotlight_search`, and
        displays the result count.  When exactly one result is found the
        active panel navigates to its parent directory.
        """
        if not _MACOS_AVAILABLE:
            QMessageBox.information(self, tr("Not Available"),
                                    tr("Spotlight search is only available on macOS."))
            return

        query, ok = QInputDialog.getText(
            self, tr("Spotlight Search"), tr("Enter Spotlight query:")
        )
        if not ok or not query.strip():
            return

        from .dialogs import FileOpProgressDialog
        parent_widget = self if isinstance(self, QWidget) else None
        dlg = FileOpProgressDialog(tr("Spotlight Search"), parent_widget)
        dlg.file_label.setText(tr("Searching with Spotlight..."))
        dlg.progress_bar.setRange(0, 0)
        dlg.speed_label.setVisible(False)
        dlg.eta_label.setVisible(False)
        dlg.pause_btn.setVisible(False)
        dlg.bg_btn.setVisible(False)

        worker = _SpotlightSearchWorker(query.strip())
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

        results = worker.results

        if not results:
            QMessageBox.information(self, tr("Spotlight Search"),
                                    tr("No results found."))
            return

        # Show results count and navigate active panel to the first result's parent
        first_path = results[0]
        parent_dir = os.path.dirname(first_path)

        detail = "\n".join(results[:20])
        if len(results) > 20:
            detail += "\n" + safe_tr("… and %d more", len(results) - 20)

        QMessageBox.information(
            self, safe_tr("Spotlight Search – %d result(s)", len(results)),
            detail
        )

        # Navigate active panel to the directory of the first result
        if os.path.isdir(parent_dir):
            self.cmd_ChangeDir(parent_dir)
