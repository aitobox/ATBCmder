"""Password dialog for opening encrypted/password-protected PDF documents."""
from __future__ import annotations

from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QCheckBox, QWidget
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.ui.theme_binding import bind_style
from atbcmder.core.theme_metrics import font_px, insets, space


class PdfPasswordDialog(QDialog):
    """Dialog prompting the user for password to unlock an encrypted PDF document."""

    def __init__(self, filename: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._filename: str = filename
        self._using_default_error: bool = False
        self.setModal(True)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("lg"))

        # Header / prompt
        self.prompt_label = QLabel(self)
        self.prompt_label.setWordWrap(True)
        layout.addWidget(self.prompt_label)

        # Password input row with show/hide toggle
        input_container = QWidget(self)
        input_layout = QHBoxLayout(input_container)
        input_layout.setContentsMargins(0, 0, 0, 0)
        input_layout.setSpacing(space("sm"))

        self.password_input = QLineEdit(self)
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.textChanged.connect(self._clear_error)

        self.toggle_echo_btn = QPushButton("👁", self)
        self.toggle_echo_btn.setCheckable(True)
        self.toggle_echo_btn.setFixedWidth(36)
        self.toggle_echo_btn.setStyleSheet("padding: 2px 4px;")
        self.toggle_echo_btn.clicked.connect(self._toggle_echo_mode)

        input_layout.addWidget(self.password_input)
        input_layout.addWidget(self.toggle_echo_btn)
        layout.addWidget(input_container)

        # Error label (hidden by default)
        self.error_label = QLabel(self)
        bind_style(self.error_label, f"color: {{danger}}; font-size: {font_px('footnote')}px;")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        # Remember for session checkbox
        self.remember_chk = QCheckBox(self)
        layout.addWidget(self.remember_chk)

        # Action buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.cancel_btn = QPushButton(self)
        self.cancel_btn.clicked.connect(self.reject)

        self.ok_btn = QPushButton(self)
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)

        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addWidget(self.ok_btn)
        layout.addLayout(btn_layout)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Refresh dialog UI strings on language change."""
        self.setWindowTitle(tr("Password Required"))
        prompt_text = (
            safe_tr("The document '%s' is password-protected. Please enter the password:", self._filename)
            if self._filename
            else tr("This PDF document is password-protected. Please enter the password:")
        )
        self.prompt_label.setText(prompt_text)
        self.password_input.setPlaceholderText(tr("Enter password..."))
        self.toggle_echo_btn.setToolTip(tr("Show/Hide password"))
        self.remember_chk.setText(tr("Remember password for this session"))
        self.cancel_btn.setText(tr("Cancel"))
        self.ok_btn.setText(tr("OK"))
        if self._using_default_error and self.error_label.isVisible():
            self.error_label.setText(tr("Incorrect password. Please try again."))

    def _toggle_echo_mode(self) -> None:
        if self.toggle_echo_btn.isChecked():
            self.password_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

    def _clear_error(self) -> None:
        self._using_default_error = False
        self.error_label.hide()
        self.error_label.setText("")

    def show_error(self, message: Optional[str] = None) -> None:
        """Display an error message for incorrect password."""
        self._using_default_error = message is None
        self.error_label.setText(message or tr("Incorrect password. Please try again."))
        self.error_label.show()
        self.password_input.selectAll()
        self.password_input.setFocus()

    def get_password(self) -> str:
        """Return the entered password string."""
        return self.password_input.text()

    def is_remember_requested(self) -> bool:
        """Return whether user checked 'Remember password for this session'."""
        return self.remember_chk.isChecked()
