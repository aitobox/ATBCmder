"""
Small widgets and helpers used by ``MainWindow``.

``SemanticCommandEdit``, ``TrashUnavailableDialog``, the macOS QuickLook /
Spotlight import, command aliases and Qt object/worker/sort helpers.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import Qt, Signal, QEvent, QAbstractItemModel
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QVBoxLayout,
    QWidget,
    QLineEdit,
    QLabel,
    QDialog,
    QCheckBox,
    QDialogButtonBox,
    QAbstractItemView,
)

from ..core.i18n import tr, safe_tr


AUDIO_EXTS = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac")


class SemanticCommandEdit(QLineEdit):
    escape_pressed = Signal()
    completion_requested = Signal()        # Tab in semantic mode
    shell_tab_requested = Signal()         # Tab in shell mode (filename completion)
    completion_moved = Signal(int)
    keyboard_exit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Will be set by MainWindow so we know whether we're in semantic mode
        self._semantic_mode_getter = lambda: False

    def event(self, event: QEvent) -> bool:
        if (event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent)
                and (event.key() == Qt.Key.Key_Backtab or
                     (event.key() == Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ShiftModifier))):
            self.focusNextPrevChild(False)
            self.keyboard_exit_requested.emit()
            event.accept()
            return True
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Tab
        ):
            if self._semantic_mode_getter():
                self.completion_requested.emit()
            else:
                self.shell_tab_requested.emit()
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.escape_pressed.emit()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.completion_moved.emit(-1 if event.key() == Qt.Key.Key_Up else 1)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            super().keyPressEvent(event)
            event.accept()
            return
        super().keyPressEvent(event)

# macOS-specific integrations (gracefully skipped on other platforms)
try:
    from ..platform.macos import show_quicklook, spotlight_search as _spotlight_search  # noqa: F401 - used by main_window_open
    _MACOS_AVAILABLE = True
except ImportError:
    _MACOS_AVAILABLE = False


class TrashUnavailableDialog(QDialog):
    def __init__(self, path: str, error_message: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resolution = "skip"
        self.apply_to_all = False
        self._name = os.path.basename(path)
        self._error_message = error_message.strip()

        layout = QVBoxLayout(self)
        self.lbl_message = QLabel(self)
        self.lbl_message.setWordWrap(True)
        layout.addWidget(self.lbl_message)

        # The OS error text is shown verbatim (it is already localized by the
        # system, or is a raw diagnostic), so it is not passed through tr().
        self.lbl_detail = QLabel(self._error_message, self)
        self.lbl_detail.setWordWrap(True)
        self.lbl_detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_detail.setEnabled(False)  # muted secondary text
        self.lbl_detail.setVisible(bool(self._error_message))
        layout.addWidget(self.lbl_detail)

        self.checkbox_apply_all = QCheckBox(self)
        layout.addWidget(self.checkbox_apply_all)

        btn_box = QDialogButtonBox(self)
        self.btn_delete = btn_box.addButton("", QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_cancel = btn_box.addButton("", QDialogButtonBox.ButtonRole.RejectRole)
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Trash Unavailable"))
        self.lbl_message.setText(
            safe_tr("The volume does not have a Trash (recycle bin).\n\n"
               "\"%s\" will be permanently deleted and cannot be recovered.\n\n"
               "Do you want to permanently delete this item?", self._name)
        )
        self.checkbox_apply_all.setText(tr("Do the same for all remaining items"))
        self.btn_delete.setText(tr("Delete"))
        self.btn_cancel.setText(tr("Cancel"))

    def _on_accept(self) -> None:
        self.resolution = "delete"
        self.apply_to_all = self.checkbox_apply_all.isChecked()
        self.accept()


CMD_ALIASES: dict[str, str] = {
    "cm_MakeDir": "cm_MkDir",
    "cm_ShowSysFiles": "cm_ShowHiddenFiles",
    "cm_CheckSumCalc": "cm_CalculateChecksum",
    "cm_ChecksumCalc": "cm_CalculateChecksum",
    "cm_CheckSumVerify": "cm_VerifyChecksum",
    "cm_ChecksumVerify": "cm_VerifyChecksum",
    "cm_HorizontalPanels": "cm_HorizontalFilePanels",
    "cm_FileProperties": "cm_SetFileProperties",
    "cm_Rename": "cm_RenameOnly",
    "cm_CheckForUpdate": "cm_CheckForUpdates",
}


def _safe_delete_later(obj: Any) -> None:
    """Safely call deleteLater() on a Qt object if supported and not already deleted."""
    if obj is not None and hasattr(obj, "deleteLater") and callable(obj.deleteLater):
        try:
            obj.deleteLater()
        except RuntimeError:
            pass


def _connect_worker_completion(worker: Any, slot: Any) -> None:
    """Connect exactly one completion signal of ``worker`` to ``slot``.

    StreamCopyWorker emits both ``operation_completed`` and ``finished`` for the
    same outcome; connecting both would run the slot (and its error dialog) twice.
    """
    if hasattr(worker, "operation_completed"):
        worker.operation_completed.connect(slot)
    elif hasattr(worker, "finished"):
        worker.finished.connect(slot)


def _sort_model_once(view: QAbstractItemView | None, model: QAbstractItemModel, column: int, order: Qt.SortOrder) -> None:
    """Update the header indicator and sort *model* exactly once.

    A sorting-enabled view already calls ``model.sort`` when its indicator
    changes, so the explicit call is only made when the indicator stays put
    (or there is no such view).
    """
    header = view.horizontalHeader() if hasattr(view, "horizontalHeader") else None
    if header is not None and view.isSortingEnabled() and (
        header.sortIndicatorSection() != column or header.sortIndicatorOrder() != order
    ):
        header.setSortIndicator(column, order)  # the view re-sorts the model
        return
    if header is not None:
        header.setSortIndicator(column, order)
    model.sort(column, order)
