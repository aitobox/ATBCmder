"""
Script Manager (cm_ScriptManager): list, create, edit, run and remove the user's Lua scripts.

:class:`ScriptRun` runs one script on a worker thread behind a cancellable progress dialog
and reports the outcome; ``MainWindow.run_lua_script`` (``main_window_scripts.py``) uses it
for cm_RunScript and cm_ExecuteScript as well.
"""
from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QObject, Qt, Signal
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space
from atbcmder.scripting.dc_api import DCApi
from .dialog_chrome import DialogHeaderBar, make_hairline_divider
from .theme_binding import bind_style
from atbcmder.scripting.script_manager import ScriptInfo, ScriptManager
from atbcmder.scripting.script_runner import ScriptRunner, ask_user_to_run_command
from atbcmder.utils.qt_utils import retire_cancelled_thread

if TYPE_CHECKING:
    from atbcmder.ui.main_window import MainWindow

logger = logging.getLogger(__name__)

_STOP_WAIT_MS = 2000


class ScriptRun(QObject):
    """One Lua script run: worker thread, progress dialog with Stop, outcome report.

    The DC API sees the active panel's folder and selection. When the script finishes, a
    folder it chose with ``DC.SetPanel`` opens in the active panel and both panels refresh,
    since a script may have changed files.
    """

    done = Signal()

    def __init__(self, window: "MainWindow", source: str, args: Optional[list[str]] = None) -> None:
        super().__init__(window)
        self._window = window
        panel = window.active_panel
        self._model = panel.current_model() if panel else None
        self._start_path = getattr(self._model, "current_path", "") or os.getcwd()
        self._api = DCApi()
        self._api.set_context(self._start_path, window._get_selected_or_current_paths())
        self._runner: Optional[ScriptRunner] = ScriptRunner(
            source,
            confirm=lambda cmd: ask_user_to_run_command(cmd, parent=self._ui_parent()),
            dc_api=self._api,
            args=args,
        )
        self._runner.finished_ok.connect(self._on_ok)
        self._runner.failed.connect(self._on_failed)
        self._runner.finished.connect(self._on_thread_finished)
        self._progress: Optional[QProgressDialog] = None
        self._outcome: tuple[bool, str] = (False, "")
        self._cancel_requested = False

    @property
    def is_running(self) -> bool:
        return self._runner is not None and self._runner.isRunning()

    def _ui_parent(self) -> QWidget:
        """The visible progress dialog or active modal window, so dialogs stay on top."""
        if (
            self._progress is not None
            and shiboken_is_valid(self._progress)
            and self._progress.isVisible()
        ):
            return self._progress
        return QApplication.activeModalWidget() or self._window

    def start(self) -> None:
        self._progress = QProgressDialog(tr("Running script..."), tr("Stop"), 0, 0, self._ui_parent())
        self._progress.setWindowTitle(tr("Run Script"))
        self._progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress.setMinimumDuration(400)
        self._progress.setAutoClose(False)
        self._progress.setAutoReset(False)
        self._progress.canceled.connect(self.cancel)
        assert self._runner is not None
        self._runner.start()

    def cancel(self) -> None:
        if self._runner is not None:
            self._cancel_requested = True
            self._runner.cancel()

    def stop_and_release(self) -> None:
        """Cancel and let go of the worker without destroying it mid-run (window closing)."""
        runner = self._runner
        if runner is None:
            return
        self.cancel()
        self._runner = None
        for signal, slot in ((runner.finished_ok, self._on_ok), (runner.failed, self._on_failed),
                             (runner.finished, self._on_thread_finished)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        retire_cancelled_thread(runner, _STOP_WAIT_MS)
        self._close_progress()

    def _on_ok(self, _result: object) -> None:
        self._outcome = (True, "\n".join(str(m) for m in self._api.messages))

    def _on_failed(self, message: str) -> None:
        self._outcome = (False, message)

    def _close_progress(self) -> None:
        if self._progress is not None:
            self._progress.canceled.disconnect(self.cancel)
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None

    def _on_thread_finished(self) -> None:
        self._close_progress()
        runner, self._runner = self._runner, None
        if runner is not None:
            runner.deleteLater()
        ok, text = self._outcome
        window = self._window
        if ok:
            if text:
                QMessageBox.information(self._ui_parent(), tr("Script Output"), text)
            else:
                window._show_panel_message(tr("The script finished."), 3000)
        elif self._cancel_requested:
            window._show_panel_message(text, 3000)
        else:
            QMessageBox.warning(self._ui_parent(), tr("Error"), text)
        self._apply_panel_changes()
        self.done.emit()

    def _apply_panel_changes(self) -> None:
        new_path = self._api.get_current_path()
        navigated = False
        if self._model is not None and new_path != self._start_path and os.path.isdir(new_path):
            self._model.navigate_to(new_path)
            navigated = True
        for panel in (self._window.left_panel, self._window.right_panel):
            model = panel.current_model() if panel else None
            if model is None or (navigated and model is self._model):
                continue
            model.refresh()


class ScriptManagerDialog(QDialog):
    """List the Lua scripts in the scripts folder and create, edit, run or remove them."""

    def __init__(self, window: "MainWindow", manager: Optional[ScriptManager] = None) -> None:
        super().__init__(window)
        self._window = window
        self._manager = manager or ScriptManager()
        self._run: Optional[ScriptRun] = None
        self.resize(640, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Script Manager"),
            symbol_name="document",
            parent=self,
        )
        self._warning = self._header_bar.subtitle_label
        self._warning.setWordWrap(True)
        layout.addWidget(self._header_bar)

        self.table = QTableWidget(0, 2, self)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(lambda _item: self._on_edit())
        layout.addWidget(self.table, 1)

        self._empty = QLabel(self)
        self._empty.setWordWrap(True)
        bind_style(self._empty, "color: {secondary};")
        layout.addWidget(self._empty)

        buttons = QWidget(self)
        row = QHBoxLayout(buttons)
        row.setContentsMargins(*insets("none"))
        row.setSpacing(space("sm"))
        self.new_btn = QPushButton(buttons)
        self.edit_btn = QPushButton(buttons)
        self.run_btn = QPushButton(buttons)
        self.delete_btn = QPushButton(buttons)
        self.delete_btn.setProperty("role", "destructive")
        self.reveal_btn = QPushButton(buttons)
        self.refresh_btn = QPushButton(buttons)
        for btn, slot in ((self.new_btn, self._on_new), (self.edit_btn, self._on_edit),
                          (self.run_btn, self._on_run), (self.delete_btn, self._on_delete),
                          (self.reveal_btn, self._on_reveal), (self.refresh_btn, self.reload)):
            btn.clicked.connect(slot)
            row.addWidget(btn)
        row.addStretch(1)
        layout.addWidget(buttons)

        layout.addWidget(make_hairline_divider(self))
        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

        self.retranslate_ui()
        self.reload()

    def retranslate_ui(self) -> None:
        title = tr("Script Manager")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        self._header_bar.set_subtitle(tr("Scripts can read, change and delete your files. Run only scripts you trust."))
        self.table.setHorizontalHeaderLabels([tr("Name"), tr("Description")])
        self.new_btn.setText(tr("New Script..."))
        self.edit_btn.setText(tr("Edit"))
        self.run_btn.setText(tr("Run Script"))
        self.delete_btn.setText(tr("Delete"))
        from atbcmder.platform.file_manager import reveal_in_file_manager_label
        self.reveal_btn.setText(reveal_in_file_manager_label())
        self.refresh_btn.setText(tr("Refresh"))
        close_btn = self.button_box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn is not None:
            close_btn.setText(tr("Close"))
        self._empty.setText(safe_tr("No Lua scripts in %s yet.", str(self._manager.scripts_dir)))

    # --- list ---------------------------------------------------------------

    def reload(self, select: str = "") -> None:
        scripts = self._manager.scan()
        self.table.setRowCount(0)
        for info in scripts:
            r = self.table.rowCount()
            self.table.insertRow(r)
            name_item = QTableWidgetItem(info.name)
            name_item.setData(Qt.ItemDataRole.UserRole, info.filepath)
            name_item.setToolTip(info.filepath)
            self.table.setItem(r, 0, name_item)
            self.table.setItem(r, 1, QTableWidgetItem(info.description))
            if info.name == select:
                self.table.selectRow(r)
        if self.table.rowCount() and not self.table.selectedItems():
            self.table.selectRow(0)
        self._empty.setVisible(not scripts)
        self._update_buttons()

    def selected_script(self) -> Optional[ScriptInfo]:
        rows = {index.row() for index in self.table.selectionModel().selectedRows()}
        if not rows:
            return None
        item = self.table.item(min(rows), 0)
        return self._manager.get_script(item.text()) if item else None

    def _update_buttons(self) -> None:
        has = self.selected_script() is not None
        running = self._run is not None and self._run.is_running
        for btn in (self.edit_btn, self.delete_btn, self.reveal_btn):
            btn.setEnabled(has)
        self.run_btn.setEnabled(has and not running)

    # --- actions ------------------------------------------------------------

    def _on_new(self) -> None:
        name, ok = QInputDialog.getText(self, tr("New Script..."), tr("Script name:"))
        name = name.strip() if ok else ""
        if not name:
            return
        if name.lower().endswith(".lua"):
            name = name[:-4]
        if not self._manager.create_script(name):
            QMessageBox.warning(self, tr("Script Manager"),
                                tr("A script with this name already exists, or the name is not valid."))
            return
        self.reload(select=name)
        self._on_edit()

    def _on_edit(self) -> None:
        info = self.selected_script()
        if info is not None:
            self._window._open_editor(info.filepath)

    def _on_run(self) -> None:
        info = self.selected_script()
        if info is None:
            return
        run = self._window.run_lua_script(info.filepath)
        if run is not None:
            self._run = run
            run.done.connect(self._on_run_done)
            self._update_buttons()

    def _on_run_done(self) -> None:
        self._run = None
        self._update_buttons()

    def _on_delete(self) -> None:
        info = self.selected_script()
        if info is None:
            return
        answer = QMessageBox.question(
            self, tr("Script Manager"), safe_tr('Move the script "%s" to the Trash?', info.name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        from atbcmder.platform.macos import send_to_trash

        try:
            send_to_trash(info.filepath)
        except OSError as exc:
            QMessageBox.warning(self, tr("Error"), safe_tr("Could not move to the Trash: %s", str(exc)))
        self.reload()

    def _on_reveal(self) -> None:
        info = self.selected_script()
        if info is not None:
            self._window._reveal_in_finder([info.filepath])
