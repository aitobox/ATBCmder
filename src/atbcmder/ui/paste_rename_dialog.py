"""Name a clipboard copy without overwriting the existing item."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from atbcmder.core.clipboard_copy import validate_copy_name
from atbcmder.core.i18n import safe_tr, tr


class PasteRenameDialog(QDialog):
    """Offer a custom name or automatic naming for the remaining batch."""

    def __init__(self, source: str, dest_dir: str, suggestion: str,
                 reserved: set[str], multiple: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source = source
        self._dest_dir = dest_dir
        self._reserved = reserved
        self._error = ""
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        self.description = QLabel()
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        self.name_label = QLabel()
        self.name_edit = QLineEdit(suggestion)
        self.name_label.setBuddy(self.name_edit)
        layout.addWidget(self.name_label)
        layout.addWidget(self.name_edit)
        self.auto_rename = QCheckBox()
        self.auto_rename.setVisible(multiple)
        self.auto_rename.toggled.connect(self.name_edit.setDisabled)
        layout.addWidget(self.auto_rename)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.retranslate_ui()
        self.name_edit.setFocus()
        stem = suggestion if os.path.isdir(source) and not os.path.islink(source) else os.path.splitext(suggestion)[0]
        self.name_edit.setSelection(0, len(stem.encode("utf-16-le", "surrogatepass")) // 2)

    def accept(self) -> None:
        if not self.auto_rename.isChecked():
            try:
                validate_copy_name(self.name_edit.text(), self._dest_dir, self._reserved)
            except ValueError as exc:
                self._error = str(exc)
                self.retranslate_ui()
                self.name_edit.setFocus()
                return
        super().accept()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Rename Copy"))
        self.description.setText(safe_tr('An item named "%s" already exists. Choose a name for the copy.', os.path.basename(self._source.rstrip(os.sep))))
        self.name_label.setText(tr("New name:"))
        self.name_edit.setAccessibleName(tr("New name:"))
        self.auto_rename.setText(tr("Automatically rename all duplicate items"))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Copy"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        if self._error == "invalid_name":
            self.error_label.setText(tr("Enter a valid file name without path separators."))
        elif self._error:
            self.error_label.setText(tr("That name is already in use. Choose another name."))
        else:
            self.error_label.clear()
