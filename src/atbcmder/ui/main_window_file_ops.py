"""
Copy/move/delete orchestration, background operation indicators and conflict prompts.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QThread
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QHBoxLayout,
    QWidget,
    QMessageBox,
    QInputDialog,
    QApplication,
    QToolButton,
    QProgressBar,
)

from ..core.i18n import tr, safe_tr
from .file_panel import FilePanel
from ..utils.qt_utils import delete_thread_when_finished, safe_qthread_cleanup
from .dialogs import DirConflictDialog, OverwriteDialog
from ..core.transfer_queue import STATUS_CANCELLED, TransferTask, get_queue_manager
from .main_window_support import TrashUnavailableDialog, _safe_delete_later
from atbcmder.core.theme_metrics import insets, space

if TYPE_CHECKING:
    # Annotations only: tests patch ``main_window.FileOpProgressDialog``.
    from ..core.copy_options import CopyOptions
    from .dialogs import FileOpProgressDialog


def _parent_dir(path: str) -> str:
    """Normalised parent directory of a local or ``vfs://`` path."""
    if "://" in path:
        return path.rstrip("/").rpartition("/")[0]
    return os.path.dirname(os.path.normpath(path))


def _is_real_failure(task: TransferTask | None, message: str) -> bool:
    """False for cancellations, which are user-initiated and never reported as errors."""
    if message == "Cancelled":
        return False
    return getattr(task, "status", None) != STATUS_CANCELLED


def _model_shows_any(model: object, sources: list[str] | None) -> bool:
    """True if *model*'s listing can contain any of *sources* (issue #230).

    Compares parent directories instead of string prefixes, so ``/`` does not
    match every path and ``/foo`` does not match ``/foobar``. A flat view also
    lists descendants, so it matches anything inside its tree.
    """
    if not sources:
        return False
    panel_path = getattr(model, "current_path", "") or ""
    if not panel_path or panel_path.startswith("search://"):
        return False
    is_url = "://" in panel_path
    norm = panel_path.rstrip("/") if is_url else os.path.normpath(panel_path)
    if getattr(model, "flat_view", False) is True:
        sep = "/" if is_url else os.sep
        root = norm if norm.endswith(sep) else norm + sep
        return any(s.startswith(root) for s in sources)
    return any(_parent_dir(s) == norm for s in sources)


class FileOperationsMixin:
    """Copy/move/delete orchestration, background operation indicators and conflict prompts. Mixed into ``MainWindow``."""

    def cmd_Edit(self) -> None:
        panel = self.active_panel
        if not panel:
            return
        model = panel.current_model()
        view = panel.current_view()
        if not model or not view:
            return

        row = view.currentIndex().row()
        entry = model.entry_at(row) if row >= 0 else None
        if row < 0 or (entry and entry.name == ".."):
            cur_path = getattr(model, "current_path", "") or ""
            if cur_path.startswith("search://"):
                QMessageBox.warning(
                    self,
                    tr("Warning"),
                    tr("Cannot copy into search results. Choose a real folder as the target."),
                )
                return

            name, ok = QInputDialog.getText(self, tr("New File"), tr("Enter name of new file:"))
            if ok and name:
                name = name.strip()
                if not name:
                    return
                if cur_path.startswith("vfs://"):
                    from ..vfs.vfs_manager import join_vfs_uri
                    filepath = join_vfs_uri(cur_path, name)
                    if "://" in filepath[6:]:
                        self._open_new_vfs_editor(filepath, name)
                        return
                    QMessageBox.warning(
                        self,
                        tr("Error"),
                        safe_tr("Could not create file: %s", filepath),
                    )
                    return

                filepath = os.path.join(cur_path, name)

                if os.path.isdir(filepath):
                    QMessageBox.critical(
                        self,
                        tr("Error"),
                        tr("A directory with that name already exists."),
                    )
                    return

                if os.path.islink(filepath) and not os.path.exists(filepath):
                    QMessageBox.critical(
                        self,
                        tr("Error"),
                        safe_tr("Could not create file: %s", filepath),
                    )
                    return

                if not os.path.exists(filepath):
                    try:
                        with open(filepath, "w", encoding="utf-8") as f:
                            f.write("")
                    except OSError as e:
                        QMessageBox.critical(self, tr("Error"), safe_tr("Could not create file: %s", str(e)))
                        return
                    model.refresh()
                self._open_editor(filepath)
            return

        if entry and not entry.is_dir:
            self._open_editor(entry.path)

    def _get_selected_or_current_paths(self, panel: FilePanel | None = None) -> list[str]:
        target_panel = panel or self.active_panel
        if not target_panel:
            return []
        model = target_panel.current_model()
        view = target_panel.current_view()
        if not model or not view:
            return []

        selected_entries = model.selected_entries()
        if selected_entries:
            return [e.path for e in selected_entries if e.name != ".."]

        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry and entry.name != "..":
                return [entry.path]
        return []

    def cmd_Copy(self) -> None:
        self._handle_copy_move(move=False)

    def cmd_Move(self) -> None:
        self._handle_copy_move(move=True)

    def _enqueue_copy_move(
        self,
        sources: list[str],
        dest: str,
        move: bool,
        opts: CopyOptions,
        queue_index: int,
        rename_to: str = "",
        dest_may_be_file: bool = False,
    ) -> None:
        """Add a copy/move task to the background transfer queue."""
        title = tr("Move") if move else tr("Copy")
        task = TransferTask(
            sources=sources,
            dest=dest,
            move=move,
            options=opts,
            title=title,
            rename_to=rename_to,
            dest_may_be_file=dest_may_be_file,
        )
        mgr = get_queue_manager()
        if not 0 <= queue_index < len(mgr.queues):
            queue_index = 0  # the manager falls back to Queue #1 as well
        mgr.enqueue(task, queue_index)
        self._show_panel_message(safe_tr("Added to Queue #%d", queue_index + 1), 4000)
        indicator = getattr(self, "_queue_indicator", None)
        if indicator is not None:
            indicator.refresh()

    def _on_background_requested(self, dialog: FileOpProgressDialog, worker: QThread, title: str) -> None:
        """Hide the progress dialog but keep the worker running in background.

        Add a small progress indicator button to the toolbar rightmost position
        so the user can click it to restore the full progress dialog.
        """
        if not dialog or not worker:
            return

        # Disconnect the dialog's signals so closing it doesn't affect the worker
        try:
            dialog.cancel_requested.disconnect()
            dialog.pause_requested.disconnect()
            dialog.resume_requested.disconnect()
        except (TypeError, RuntimeError):
            pass

        # Hide the dialog
        dialog.accept()

        # Create a background progress indicator in the toolbar
        self._add_background_indicator(worker, dialog, title)

    def _add_background_indicator(self, worker: QThread, dialog: FileOpProgressDialog, title: str) -> None:
        """Add a small progress button to the right panel's drive bar for a backgrounded operation."""
        container = QWidget(self.right_panel)
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(*insets("xxs", "none"))
        container_layout.setSpacing(space("xs"))

        btn = QToolButton(container)
        btn.setText(f"{title}  0%")
        btn.setToolTip(title)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        mini_bar = QProgressBar(container)
        mini_bar.setFixedWidth(50)
        mini_bar.setFixedHeight(12)
        mini_bar.setRange(0, 100)
        mini_bar.setValue(0)
        mini_bar.setTextVisible(False)

        container_layout.addWidget(btn)
        container_layout.addWidget(mini_bar)

        # Add to the right panel's bg_ops_container (rightmost in drive bar)
        bg_parent = self.right_panel.bg_ops_container
        bg_parent.layout().addWidget(container)

        # Track the backgrounded operation
        bg_entry = {
            "worker": worker,
            "dialog": dialog,
            "title": title,
            "container": container,
            "button": btn,
            "progress_bar": mini_bar,
        }
        self._background_ops.append(bg_entry)
        self._sync_background_indicators_visibility()

        # Connect worker progress to update the mini bar and tooltip
        if hasattr(worker, "progress_detailed"):
            worker.progress_detailed.connect(
                lambda name, bd, bt, fd, ft, spd, eta, e=bg_entry: self._update_bg_progress(e, name, bd, bt)
            )
        elif hasattr(worker, "progress_updated"):
            worker.progress_updated.connect(
                lambda bd, bt, name, e=bg_entry: self._update_bg_progress(e, name, float(bd), float(bt))
            )

        # Click the button to restore the dialog
        btn.clicked.connect(lambda checked, e=bg_entry: self._restore_bg_dialog(e))

    def _update_bg_progress(self, entry: dict, current_file: str, bytes_done: float, bytes_total: float) -> None:
        """Update the mini progress bar and tooltip for a backgrounded operation."""
        if entry.get("_dead"):
            return
        if bytes_total > 0:
            pct = min(100, int((bytes_done / bytes_total) * 100))
        else:
            pct = 0
        bar = entry.get("progress_bar")
        btn = entry.get("button")
        try:
            if bar:
                bar.setValue(pct)
            if btn:
                btn.setText(f"{entry['title']}  {pct}%")
                btn.setToolTip(f"{entry['title']}: {current_file}")
        except RuntimeError:
            # C++ widget already deleted — mark entry as dead to skip future updates.
            entry["_dead"] = True

    def _restore_bg_dialog(self, entry: dict) -> None:
        """Restore the full progress dialog for a backgrounded operation."""
        worker = entry.get("worker")
        dialog = entry.get("dialog")
        if not worker or not dialog:
            return

        if hasattr(dialog, "_is_backgrounded"):
            dialog._is_backgrounded = False

        # Re-connect dialog control signals
        try:
            dialog.cancel_requested.connect(worker.cancel)
        except (TypeError, RuntimeError, AttributeError):
            pass
        try:
            dialog.pause_requested.connect(worker.pause)
            dialog.resume_requested.connect(worker.resume)
        except (TypeError, RuntimeError, AttributeError):
            pass

        # Remove the indicator from the toolbar
        self._remove_bg_indicator(entry)

        # Re-show the dialog
        if not dialog.isVisible():
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()

    def _sync_background_indicators_visibility(self) -> None:
        """Keep the shared container visible for transfers or background audio."""
        audio = getattr(self, "_audio_bg_widget", None)
        # isVisible() would also be false when the shared parent was hidden.
        audio_backgrounded = audio is not None and shiboken_is_valid(audio) and not audio.isHidden()
        indicator = getattr(self, "_queue_indicator", None)
        queue_active = indicator is not None and shiboken_is_valid(indicator) and indicator.is_active
        self.right_panel.bg_ops_container.setVisible(
            bool(getattr(self, "_background_ops", None)) or audio_backgrounded or queue_active
        )

    def _remove_bg_indicator(self, entry: dict) -> None:
        """Remove a background indicator from the right panel's drive bar."""
        # Mark as dead so the progress lambda stops touching deleted widgets.
        entry["_dead"] = True

        # No longer disconnecting the progress signal to prevent killing the dialog's slot.
        # The background lambda will naturally no-op due to `entry["_dead"] = True`.

        container = entry.get("container")
        if container:
            bg_parent = self.right_panel.bg_ops_container
            bg_parent.layout().removeWidget(container)
            container.hide()
            _safe_delete_later(container)

        if entry in self._background_ops:
            self._background_ops.remove(entry)

        self._sync_background_indicators_visibility()

    def cmd_OperationsPanel(self) -> None:
        """Show the background operations queue viewer dialog (alias for cmd_OperationsViewer)."""
        self.cmd_OperationsViewer()


    def _on_operation_finished(self, success: bool = True, message: str = "") -> None:
        worker = self.sender()
        if worker in getattr(self, '_active_workers', set()):
            self._active_workers.discard(worker)
            # The custom finished(bool, str) is emitted inside run(); delete only
            # once the native QThread has actually stopped.
            if isinstance(worker, QThread):
                delete_thread_when_finished(worker)
            else:
                _safe_delete_later(worker)

        # Clean up any background indicator for this worker
        for entry in list(self._background_ops):
            if entry.get("worker") is worker:
                self._remove_bg_indicator(entry)
                break

        # Close and clean up the dialog associated with this specific worker
        dlg = getattr(self, '_worker_dialogs', {}).pop(worker, None)
        if dlg:
            if hasattr(dlg, "accept") and callable(dlg.accept):
                dlg.accept()
            _safe_delete_later(dlg)
        elif self._op_dialog and worker == self._op_worker:
            if hasattr(self._op_dialog, "accept") and callable(self._op_dialog.accept):
                self._op_dialog.accept()
            _safe_delete_later(self._op_dialog)

        if worker == self._op_worker:
            self._op_worker = None
            self._op_dialog = None

        if not success and message != "Cancelled":
            QMessageBox.critical(self, tr("Operation Failed"), message)

        is_move = (
            getattr(worker, 'is_move', False)
            or getattr(worker, 'move', False)
            or getattr(worker, '_move', False)
            or (hasattr(self, '_op_dialog_title') and self._op_dialog_title and tr("Move") in self._op_dialog_title)
        )
        if is_move:
            sources = getattr(worker, 'sources', None) or getattr(worker, '_sources', [])
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for tab in getattr(panel, 'tabs', []):
                        model = getattr(tab, 'model', None)
                        if model:
                            has_sources = _model_shows_any(model, sources)
                            if has_sources or (panel == self.active_panel and tab == panel.current_tab()):
                                model.deselect_all()

        # Only reset file_op_in_progress when ALL active operations have completed
        if not self._active_workers:
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for model in panel.all_models():
                        model.set_file_op_in_progress(False)
                        model.refresh()
        else:
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for model in panel.all_models():
                        model.refresh()

    def _on_queue_task_finished(self, task: TransferTask | None, success: bool, message: str) -> None:
        if not success and _is_real_failure(task, message):
            self._notify_queue_failure(task, message)
        if task and getattr(task, "move", False):
            sources = getattr(task, "sources", [])
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for tab in getattr(panel, 'tabs', []):
                        model = getattr(tab, 'model', None)
                        if model:
                            if _model_shows_any(model, sources):
                                model.deselect_all()
        for panel in (self.left_panel, self.right_panel):
            if panel:
                for model in panel.all_models():
                    model.refresh()

    def _notify_queue_failure(self, task: TransferTask | None, message: str) -> None:
        """Report a failed queued task without blocking the queues or stacking modal loops."""
        what = getattr(task, "description", "") or tr("Queued operation")
        detail = message or tr("The operation failed.")
        self._show_panel_message(safe_tr("Queued operation failed: %s", what), 6000)
        box = QMessageBox(self)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle(tr("Queued Operation Failed"))
        box.setText(safe_tr("A background queue operation failed: %s", what))
        box.setInformativeText(detail)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.setWindowModality(Qt.WindowModality.NonModal)
        self._queue_failure_boxes = [b for b in getattr(self, "_queue_failure_boxes", []) if shiboken_is_valid(b)]
        self._queue_failure_boxes.append(box)
        box.show()

    def _on_conflict_detected(self, src: str, dest: str) -> None:
        dlg = OverwriteDialog(src, dest, self)
        dlg.exec()
        choice = dlg.resolution
        worker = self.sender()
        if worker:
            worker.resolve_conflict(choice)

    def _on_queue_conflict_detected(self, task: TransferTask, src: str, dest: str) -> None:
        dlg = OverwriteDialog(src, dest, self)
        dlg.exec()
        choice = dlg.resolution
        worker = getattr(task, "worker", None)
        if worker and hasattr(worker, "resolve_conflict"):
            worker.resolve_conflict(choice)

    def _on_queue_dir_conflict_detected(self, task: TransferTask, src: str, dest: str) -> None:
        """Answer a directory conflict raised by a background queue task."""
        dlg = DirConflictDialog(src, dest, self)
        try:
            dlg.exec()
            choice = dlg.resolution
        finally:
            _safe_delete_later(dlg)
        worker = getattr(task, "worker", None)
        if worker and hasattr(worker, "resolve_dir_conflict"):
            worker.resolve_dir_conflict(choice)

    def _on_dir_conflict_detected(self, src: str, dest: str) -> None:
        """Handle a directory-already-exists conflict by showing DirConflictDialog."""
        dlg = DirConflictDialog(src, dest, self)
        dlg.exec()
        choice = dlg.resolution
        worker = self.sender()
        if worker and hasattr(worker, "resolve_dir_conflict"):
            worker.resolve_dir_conflict(choice)
        elif worker and hasattr(worker, "resolve_conflict"):
            # Fallback for workers that don't have a separate dir resolution slot
            worker.resolve_conflict("cancel" if choice == "cancel" else "skip")

    def _on_trash_unavailable(self, path: str, error_message: str) -> None:
        dlg = TrashUnavailableDialog(path, error_message, self)
        try:
            dlg.exec()
            choice = dlg.resolution
            apply_to_all = dlg.apply_to_all
        finally:
            _safe_delete_later(dlg)
        worker = self.sender()
        if worker:
            worker.resolve_no_trash(choice, apply_to_all)

    def _has_active_operations(self) -> bool:
        """Return True if copy/move/delete/wipe workers run or background queues hold tasks."""
        if self._op_worker is not None and self._op_worker.isRunning():
            return True
        for entry in self._background_ops:
            w = entry.get("worker")
            if w is not None and w.isRunning():
                return True
        if self._active_workers:
            for w in self._active_workers:
                if w.isRunning():
                    return True
        return get_queue_manager().has_active_tasks()

    def _cancel_all_operations(self) -> None:
        """Cancel all active file operation workers and wait briefly for cleanup."""
        import time as _time

        workers: list[object] = []
        seen_ids: set[int] = set()

        def _collect(w: object | None) -> None:
            if w is not None and id(w) not in seen_ids:
                seen_ids.add(id(w))
                workers.append(w)

        _collect(getattr(self, "_op_worker", None))
        for entry in list(getattr(self, "_background_ops", [])):
            _collect(entry.get("worker"))
        for w in list(getattr(self, "_active_workers", set())):
            _collect(w)

        # Background queues: cancel every task, then wait for their threads below.
        mgr = get_queue_manager()
        mgr.cancel_all()
        for q in mgr.queues:
            if q.isRunning():
                _collect(q)

        for w in workers:
            try:
                if not w.isRunning():
                    continue
                if hasattr(w, "cancel"):
                    w.cancel()
                if hasattr(w, "requestInterruption"):
                    w.requestInterruption()
            except (RuntimeError, AttributeError):
                pass

        # Wait up to 3 seconds using QThread.wait() in short slices while pumping
        # Qt events so finished signals and UI-bound conflict resolutions settle.
        deadline = _time.monotonic() + 3.0
        while _time.monotonic() < deadline:
            QApplication.processEvents()
            for w in list(getattr(self, "_active_workers", set())):
                _collect(w)
            running_workers = []
            for w in workers:
                try:
                    if w.isRunning():
                        running_workers.append(w)
                except (RuntimeError, AttributeError):
                    pass
            if not running_workers:
                break

            remaining_ms = max(1, int((deadline - _time.monotonic()) * 1000))
            slice_ms = min(50, remaining_ms)
            waited_native = False
            for w in running_workers:
                if isinstance(w, QThread) or hasattr(w, "wait"):
                    try:
                        w.wait(slice_ms)
                        waited_native = True
                        break
                    except (RuntimeError, TypeError):
                        pass
            if not waited_native:
                _time.sleep(min(0.05, max(0.001, deadline - _time.monotonic())))

        # Retire any stubborn QThread that did not stop within the grace period
        # so Python/Shiboken never aborts with "QThread: Destroyed while still running".
        for w in workers:
            if isinstance(w, QThread):
                try:
                    if w.isRunning():
                        safe_qthread_cleanup(w, wait_ms=0)
                except RuntimeError:
                    pass
