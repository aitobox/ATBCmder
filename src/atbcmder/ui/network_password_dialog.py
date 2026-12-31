"""
Network Password Dialog — prompts the user for credentials to authenticate a network VFS connection.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QLineEdit,
    QCheckBox,
    QPushButton,
    QWidget,
)

from ..core.i18n import safe_tr, tr
from ..utils.qmessagebox_patch import present_as_sheet
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider


class NetworkPasswordDialog(QDialog):
    """
    Modal dialog prompting for a password when connecting to a network resource
    that has no saved or cached credentials.

    With *encrypted_key*, the path of a private key, it asks for the passphrase of that key.
    *missing_key* is the path of a private key that does not exist, which is why it asks for
    the password. Without *can_remember* it does not offer to store the answer.
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        label: str = "",
        scheme: str = "",
        host: str = "",
        user: str = "",
        port: int = 0,
        encrypted_key: str = "",
        missing_key: str = "",
        can_remember: bool = True,
    ) -> None:
        super().__init__(parent)
        self._label = label
        self._scheme = scheme.lower()
        self._host = host
        self._user = user
        self._port = port
        self._encrypted_key = encrypted_key
        self._missing_key = missing_key
        self._can_remember = can_remember

        self.setWindowTitle(tr("Network Authentication"))
        self.setMinimumWidth(420)
        self.setModal(True)
        present_as_sheet(self)

        self._build_ui()
        self._update_connect_state()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(space("lg"))
        layout.setContentsMargins(*insets("window"))

        # Header area (unified rounded-square protocol badge in Stylish)
        display_title = self._label or (f"{self._scheme.upper()}://{self._host}" if self._host else self._scheme.upper())
        self._header_bar = DialogHeaderBar(
            self._scheme,
            display_title,
            self._subtitle_text(display_title),
            icon_is_protocol=True,
            parent=self,
        )
        self.icon_label = self._header_bar.icon_label
        self.title_label = self._header_bar.title_label
        self.subtitle_label = self._header_bar.subtitle_label
        layout.addWidget(self._header_bar)

        # Form card
        form_card = DialogCardFrame(self)
        form = QFormLayout(form_card)
        form.setContentsMargins(*insets("lg"))
        form.setSpacing(space("sm"))
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.user_edit = QLineEdit(self._user, form_card)
        self.user_edit.setPlaceholderText(tr("username"))
        self.user_label = QLabel(tr("Username:"), form_card)
        form.addRow(self.user_label, self.user_edit)

        # Password row with eye toggle
        pass_row = QHBoxLayout()
        pass_row.setSpacing(space("xs"))
        self.pass_edit = QLineEdit(form_card)
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pass_edit.setPlaceholderText(self._secret_placeholder())
        self.pass_edit.textChanged.connect(self._update_connect_state)
        pass_row.addWidget(self.pass_edit)

        self.btn_toggle_echo = QPushButton("👁", form_card)
        self.btn_toggle_echo.setToolTip(tr("Show password"))
        self.btn_toggle_echo.setProperty("variant", "inline")
        self.btn_toggle_echo.setFixedWidth(34)
        self.btn_toggle_echo.clicked.connect(self._toggle_echo_mode)
        pass_row.addWidget(self.btn_toggle_echo)

        self.pass_label = QLabel(self._secret_label(), form_card)
        form.addRow(self.pass_label, pass_row)

        self.remember_cb = QCheckBox(tr("Remember password (stored in system keychain)"), form_card)
        self.remember_cb.setChecked(False)
        self.remember_cb.setVisible(self._can_remember)
        form.addRow("", self.remember_cb)

        layout.addWidget(form_card)
        layout.addWidget(make_hairline_divider(self))

        # Bottom buttons
        self.btn_cancel = QPushButton(tr("Cancel"))
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_connect = QPushButton(tr("Connect"))
        self.btn_connect.setDefault(True)
        self.btn_connect.clicked.connect(self.accept)

        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)
        self.button_box.addButton(self.btn_connect, QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(self.button_box)

        # Initial focus
        if not self._user:
            self.user_edit.setFocus()
        else:
            self.pass_edit.setFocus()

    def _subtitle_text(self, display_title: str) -> str:
        if self._encrypted_key:
            return safe_tr("Enter the passphrase for the private key %s", self._encrypted_key)
        server_desc = f"{self._host}:{self._port}" if self._port else self._host
        text = safe_tr("Enter authentication password for %s", (server_desc or display_title))
        if self._missing_key:
            text = safe_tr("Private key file not found: %s", self._missing_key) + "\n" + text
        return text

    def _secret_label(self) -> str:
        return tr("Passphrase:") if self._encrypted_key else tr("Password:")

    def _secret_placeholder(self) -> str:
        return tr("passphrase") if self._encrypted_key else tr("password")

    def _update_connect_state(self) -> None:
        self.btn_connect.setEnabled(bool(self.pass_edit.text()))

    def _toggle_echo_mode(self) -> None:
        if self.pass_edit.echoMode() == QLineEdit.EchoMode.Password:
            self.pass_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_toggle_echo.setToolTip(tr("Hide password"))
        else:
            self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_toggle_echo.setToolTip(tr("Show password"))

    def password(self) -> str:
        """Return the entered password."""
        return self.pass_edit.text()

    def username(self) -> str:
        """Return the entered or modified username."""
        return self.user_edit.text().strip()

    def save_password(self) -> bool:
        """Return whether user requested remembering password in system keychain."""
        return self.remember_cb.isChecked()

    def retranslate_ui(self) -> None:
        """Retranslate all UI strings upon dynamic language switch."""
        self.setWindowTitle(tr("Network Authentication"))
        display_title = self._label or (f"{self._scheme.upper()}://{self._host}" if self._host else self._scheme.upper())
        self.subtitle_label.setText(self._subtitle_text(display_title))
        self.user_label.setText(tr("Username:"))
        self.user_edit.setPlaceholderText(tr("username"))
        self.pass_label.setText(self._secret_label())
        self.pass_edit.setPlaceholderText(self._secret_placeholder())
        self.remember_cb.setText(tr("Remember password (stored in system keychain)"))
        self.btn_cancel.setText(tr("Cancel"))
        self.btn_connect.setText(tr("Connect"))
        is_masked = self.pass_edit.echoMode() == QLineEdit.EchoMode.Password
        self.btn_toggle_echo.setToolTip(tr("Show password") if is_masked else tr("Hide password"))
