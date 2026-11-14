"""
Opening files: viewers, editors, external-app fallbacks, VFS temp files and Spotlight.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os
import weakref
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QMessageBox, QInputDialog, QApplication, QWidget

from ..core.i18n import tr, safe_tr
from ..core.memory_reclaim import ReclaimReason, get_memory_reclaim_coordinator
from ..core.operation_log import LogCategory, LogStatus, write_log
from .main_window_support import _MACOS_AVAILABLE, _safe_delete_later

if _MACOS_AVAILABLE:  # defined only when the macOS integration imported
    from .main_window_support import _spotlight_search

if TYPE_CHECKING:
    from .main_window import EditorWindow

# Keep the logger name these methods had inside ``main_window``.
logger = logging.getLogger("atbcmder.ui.main_window")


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

    def _launch_associated_action(self, action: Any, filepath: str) -> bool:
        """Launch an associated external action for a file, handling VFS files if needed."""
        import subprocess
        from atbcmder.core.file_associations import substitute_tokens

        local_path = filepath
        temp_cleanup = None

        if filepath.startswith("vfs://"):
            downloaded = self._download_vfs_temp(filepath)
            if not downloaded:
                return False
            local_path = downloaded

            def _cleanup() -> None:
                if os.path.exists(local_path):
                    try:
                        os.unlink(local_path)
                    except OSError:
                        pass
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
        from atbcmder.core.file_associations import AssociationManager, substitute_tokens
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
        local_filepath = filepath
        if filepath.startswith("vfs://"):
            downloaded = self._download_vfs_temp(filepath)
            if not downloaded:
                return False
            local_filepath = downloaded

        # 1. Check for a previously remembered or configured external app choice
        assoc_mgr = AssociationManager()
        remembered = assoc_mgr.get_remembered_app(filepath, mode)
        if remembered:
            if self._launch_associated_action(remembered, local_filepath):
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

        results = _spotlight_search(query.strip())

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
