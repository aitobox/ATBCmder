"""
Network Password Dialog — prompts the user for credentials to authenticate a network VFS connection.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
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
from ..core.theme_manager import ThemeManager
from ..utils.qmessagebox_patch import present_as_sheet
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import make_hairline_divider
from .icons import get_protocol_icon
from .theme_binding import bind_style, bind_theme


_SCHEME_ICONS: dict[str, str] = {
    "sftp": "🔐",
    "ftp": "📂",
    "ftps": "🔒",
    "smb": "🖧",
    "webdav": "🌐",
    "webdavs": "🔐",
    "gdrive": "☁️",
    "dropbox": "📦",
}


class NetworkPasswordDialog(QDialog):
    """
    Modal dialog prompting for a password when connecting to a network resource
    that has no saved or cached credentials.
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        label: str = "",
        scheme: str = "",
        host: str = "",
        user: str = "",
        port: int = 0,
    ) -> None:
        super().__init__(parent)
        self._label = label
        self._scheme = scheme.lower()
        self._host = host
        self._user = user
        self._port = port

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

        # Header area
        header_layout = QHBoxLayout()
        header_layout.setSpacing(space("lg"))

        self._icon_char = _SCHEME_ICONS.get(self._scheme, "🔌")
        self.icon_label = QLabel(self._icon_char)
        icon_font = QFont()
        icon_font.setPointSize(28)
        self.icon_label.setFont(icon_font)
        self.icon_label.setFixedSize(40, 40)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(self.icon_label)

        info_layout = QVBoxLayout()
        info_layout.setSpacing(space("xxs"))
        display_title = self._label or (f"{self._scheme.upper()}://{self._host}" if self._host else self._scheme.upper())
        self.title_label = QLabel(display_title)
        title_font = QFont()
        title_font.setBold(True)
        title_font.setPointSize(13)
        self.title_label.setFont(title_font)
        info_layout.addWidget(self.title_label)

        server_desc = f"{self._host}:{self._port}" if self._port else self._host
        sub_text = safe_tr("Enter authentication password for %s", (server_desc or display_title))
        self.subtitle_label = QLabel(sub_text)
        self.subtitle_label.setWordWrap(True)
        bind_style(self.subtitle_label, "color: {secondary};")
        info_layout.addWidget(self.subtitle_label)

        header_layout.addLayout(info_layout)
        header_layout.addStretch()
        layout.addLayout(header_layout)

        layout.addWidget(make_hairline_divider(self))

        # Form layout
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.user_edit = QLineEdit(self._user)
        self.user_edit.setPlaceholderText(tr("username"))
        self.user_label = QLabel(tr("Username:"))
        form.addRow(self.user_label, self.user_edit)

        # Password row with eye toggle
        pass_row = QHBoxLayout()
        pass_row.setSpacing(space("xs"))
        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pass_edit.setPlaceholderText(tr("password"))
        self.pass_edit.textChanged.connect(self._update_connect_state)
        pass_row.addWidget(self.pass_edit)

        self.btn_toggle_echo = QPushButton("👁")
        self.btn_toggle_echo.setToolTip(tr("Show password"))
        self.btn_toggle_echo.setProperty("variant", "inline")
        self.btn_toggle_echo.setFixedWidth(34)
        self.btn_toggle_echo.clicked.connect(self._toggle_echo_mode)
        pass_row.addWidget(self.btn_toggle_echo)

        self.pass_label = QLabel(tr("Password:"))
        form.addRow(self.pass_label, pass_row)

        self.remember_cb = QCheckBox(tr("Remember password (stored in system keychain)"))
        self.remember_cb.setChecked(False)
        form.addRow("", self.remember_cb)

        layout.addLayout(form)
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

        bind_theme(self, self._apply_theme_icon)

        # Initial focus
        if not self._user:
            self.user_edit.setFocus()
        else:
            self.pass_edit.setFocus()

    def _apply_theme_icon(self) -> None:
        tm = ThemeManager.instance()
        if tm.get_theme() == "stylish":
            icon = get_protocol_icon(self._scheme, 32, tm.tokens().accent)
            self.icon_label.setText("")
            self.icon_label.setPixmap(icon.pixmap(32, 32))
        else:
            self.icon_label.clear()
            self.icon_label.setText(self._icon_char)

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
        server_desc = f"{self._host}:{self._port}" if self._port else self._host
        display_title = self._label or (f"{self._scheme.upper()}://{self._host}" if self._host else self._scheme.upper())
        self.subtitle_label.setText(safe_tr("Enter authentication password for %s", (server_desc or display_title)))
        self.user_label.setText(tr("Username:"))
        self.user_edit.setPlaceholderText(tr("username"))
        self.pass_label.setText(tr("Password:"))
        self.pass_edit.setPlaceholderText(tr("password"))
        self.remember_cb.setText(tr("Remember password (stored in system keychain)"))
        self.btn_cancel.setText(tr("Cancel"))
        self.btn_connect.setText(tr("Connect"))
        is_masked = self.pass_edit.echoMode() == QLineEdit.EchoMode.Password
        self.btn_toggle_echo.setToolTip(tr("Show password") if is_masked else tr("Hide password"))
