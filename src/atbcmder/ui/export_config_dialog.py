"""
Dialog for exporting configuration files and Keychain credentials to a ZIP archive.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import font_px, insets, space
from .dialog_chrome import DialogHeaderBar, make_hairline_divider
from .theme_binding import bind_style


class ExportConfigDialog(QDialog):
    """Dialog allowing users to export configuration and optionally Keychain credentials."""

    def __init__(self, parent: Optional[QWidget] = None, default_filename: str = "atbcmder-config.zip") -> None:
        super().__init__(parent)
        self.resize(500, 320)

        self._target_path = str(Path.home() / default_filename)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Export Configuration"),
            symbol_name="downloads",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        # 1. Target file selection
        self.grp_file = QGroupBox(self)
        file_layout = QHBoxLayout(self.grp_file)

        self.txt_path = QLineEdit(self._target_path, self.grp_file)
        self.btn_browse = QPushButton(self.grp_file)
        self.btn_browse.clicked.connect(self._on_browse)

        file_layout.addWidget(self.txt_path)
        file_layout.addWidget(self.btn_browse)
        layout.addWidget(self.grp_file)

        # 2. Keychain credentials checkbox
        self.chk_credentials = QCheckBox(self)
        self.chk_credentials.setChecked(False)
        self.chk_credentials.toggled.connect(self._on_credentials_toggled)
        layout.addWidget(self.chk_credentials)

        # 3. Encryption options
        self.grp_encryption = QGroupBox(self)
        self.grp_encryption.setEnabled(False)
        enc_layout = QFormLayout(self.grp_encryption)
        enc_layout.setSpacing(space("md"))

        self.lbl_password = QLabel(self.grp_encryption)
        self.txt_password = QLineEdit(self.grp_encryption)
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)

        self.lbl_confirm = QLabel(self.grp_encryption)
        self.txt_confirm = QLineEdit(self.grp_encryption)
        self.txt_confirm.setEchoMode(QLineEdit.EchoMode.Password)

        self.lbl_hint = QLabel(self.grp_encryption)
        bind_style(self.lbl_hint, f"color: {{secondary}}; font-size: {font_px('caption')}px;")
        self.lbl_hint.setWordWrap(True)

        enc_layout.addRow(self.lbl_password, self.txt_password)
        enc_layout.addRow(self.lbl_confirm, self.txt_confirm)
        enc_layout.addRow("", self.lbl_hint)

        layout.addWidget(self.grp_encryption)
        layout.addWidget(make_hairline_divider(self))

        # 4. Action buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton(self)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_export = QPushButton(self)
        self.btn_export.setDefault(True)
        self.btn_export.clicked.connect(self._on_export)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_export)
        layout.addLayout(btn_layout)

        self.retranslate_ui()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        """Update all user-facing strings when application language changes."""
        title = tr("Export Configuration")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        self.grp_file.setTitle(tr("Backup Destination"))
        self.btn_browse.setText(tr("Browse..."))
        self.chk_credentials.setText(
            tr("Include network connection passwords and cloud credentials (Keychain)")
        )
        self.grp_encryption.setTitle(tr("Credential Encryption (Optional)"))
        self.lbl_password.setText(tr("Password:"))
        self.txt_password.setPlaceholderText(tr("Optional encryption password"))
        self.lbl_confirm.setText(tr("Confirm:"))
        self.txt_confirm.setPlaceholderText(tr("Re-enter password to confirm"))
        self.lbl_hint.setText(
            tr("Leave blank to export credentials unencrypted (a security warning will be shown).")
        )
        self.btn_cancel.setText(tr("Cancel"))
        self.btn_export.setText(tr("Export"))

    def _on_browse(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Configuration"),
            self.txt_path.text() or "atbcmder-config.zip",
            tr("ZIP Archives (*.zip);;All Files (*)"),
        )
        if filename:
            self.txt_path.setText(filename)

    def _on_credentials_toggled(self, checked: bool) -> None:
        self.grp_encryption.setEnabled(checked)
        if not checked:
            self.txt_password.clear()
            self.txt_confirm.clear()

    def _on_export(self) -> None:
        path = self.txt_path.text().strip()
        if not path:
            QMessageBox.warning(self, tr("Invalid Destination"), tr("Please specify a destination file path."))
            return

        if self.chk_credentials.isChecked():
            pwd = self.txt_password.text()
            confirm_pwd = self.txt_confirm.text()

            if pwd:
                if pwd != confirm_pwd:
                    QMessageBox.warning(
                        self,
                        tr("Password Mismatch"),
                        tr("The encryption passwords you entered do not match. Please re-enter them."),
                    )
                    return
                if len(pwd) < 6:
                    QMessageBox.warning(
                        self,
                        tr("Password Too Short"),
                        tr("For adequate security, the encryption password must be at least 6 characters."),
                    )
                    return
            else:
                # User chose to export credentials without encryption
                confirm = QMessageBox.warning(
                    self,
                    tr("Unencrypted Credentials Warning"),
                    tr(
                        "The backup file will contain UNENCRYPTED connection passwords and cloud tokens.\n\n"
                        "Anyone with access to this file will be able to read these credentials.\n\n"
                        "Are you sure you want to proceed without password protection?"
                    ),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if confirm != QMessageBox.StandardButton.Yes:
                    return

        self._target_path = path
        self.accept()

    @property
    def target_path(self) -> str:
        return self._target_path

    @property
    def include_credentials(self) -> bool:
        return self.chk_credentials.isChecked()

    @property
    def credential_password(self) -> Optional[str]:
        if not self.include_credentials:
            return None
        pwd = self.txt_password.text()
        return pwd if pwd else None
