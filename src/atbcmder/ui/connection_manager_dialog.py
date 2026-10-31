"""
Connection Manager Dialog — full CRUD UI for saved network connections.

Shows a list of saved connections on the left and an edit form on the right.
Supports Add, Edit, Delete, Duplicate, Test, and Connect.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QVBoxLayout, QFormLayout,
    QLabel, QLineEdit, QComboBox, QCheckBox,
    QPushButton, QListWidget, QListWidgetItem, QMessageBox,
    QSplitter, QWidget, QFrame, QDialogButtonBox, QToolBar,
    QSizePolicy, QAbstractItemView,
)

from ..vfs.connection_manager import ConnectionConfig, ConnectionManager
from ..vfs.base_network import parse_vfs_url
from ..vfs.registry import create_driver
from ..vfs.cloud_auth import CloudAuthManager, get_client_credentials, is_placeholder_credential
from .network_connection_dialog import CloudOAuthWorker
from ..core.i18n import safe_tr, tr


# ---------------------------------------------------------------------------
# Background test worker (reused pattern from NetworkConnectionDialog)
# ---------------------------------------------------------------------------

class _TestWorker(QThread):
    done = Signal(bool, str)
    _host_key_confirm = Signal(str, str, str)  # hostname, fingerprint, key_type

    def __init__(
        self,
        uri: str,
        password: str,
        private_key: str = "",
        custom_client_id: str = "",
        custom_client_secret: str = "",
        parent_widget=None,
    ) -> None:
        super().__init__()
        self._uri = uri
        self._password = password
        self._private_key = private_key
        self._custom_client_id = custom_client_id
        self._custom_client_secret = custom_client_secret
        self._parent_widget = parent_widget
        self._host_key_decision: bool = False

        import threading
        self._host_key_event = threading.Event()
        self._host_key_confirm.connect(self._on_host_key_confirm_main, Qt.ConnectionType.BlockingQueuedConnection)

    def _on_host_key_confirm_main(self, hostname: str, fingerprint: str, key_type: str) -> None:
        """Runs on main thread. Shows dialog, stores answer, signals worker."""
        msg = tr(
            "The authenticity of host '{host}' cannot be established.\n\n"
            "Key type: {key_type}\n"
            "Fingerprint: {fp}\n\n"
            "Do you want to connect and trust this host?\n"
            "The key will be saved to ~/.ssh/known_hosts."
        ).format(host=hostname, key_type=key_type, fp=fingerprint)
        ret = QMessageBox.question(
            self._parent_widget,
            tr("Unknown SSH Host Key"),
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        self._host_key_decision = (ret == QMessageBox.StandardButton.Yes)
        self._host_key_event.set()

    def _host_key_callback(self, hostname: str, fingerprint: str, key_type: str) -> bool:
        """Called from worker thread. Delegates decision to main thread via signal."""
        self._host_key_event.clear()
        self._host_key_confirm.emit(hostname, fingerprint, key_type)
        self._host_key_event.wait(timeout=300)
        return self._host_key_decision

    def run(self) -> None:
        url_obj = parse_vfs_url(self._uri)
        if not url_obj:
            self.done.emit(False, tr("Invalid URI"))
            return
        if self._password:
            url_obj.password = self._password
        kwargs = {}
        if url_obj.scheme == "sftp":
            kwargs["host_key_callback"] = self._host_key_callback
            if self._private_key:
                kwargs["private_key"] = self._private_key
        elif url_obj.scheme in ("gdrive", "dropbox"):
            if self._custom_client_id:
                kwargs["custom_client_id"] = self._custom_client_id
            if self._custom_client_secret:
                kwargs["custom_client_secret"] = self._custom_client_secret
        driver = create_driver(url_obj, **kwargs)
        if not driver:
            self.done.emit(False, safe_tr("No driver for scheme: %s", url_obj.scheme))
            return
        try:
            ok = driver.connect()
            if ok:
                self.done.emit(True, tr("Connection successful ✓"))
            else:
                err_msg = getattr(driver, "last_error", "") or tr("Connection failed")
                self.done.emit(False, err_msg)
        except Exception as exc:
            self.done.emit(False, str(exc))
        finally:
            if driver and driver.is_connected:
                driver.close()


# ---------------------------------------------------------------------------
# Edit panel (right side)
# ---------------------------------------------------------------------------

_SCHEME_DEFAULTS: dict[str, int] = {
    "ftp":     21,
    "ftps":    990,
    "sftp":    22,
    "smb":     445,
    "webdav":  80,
    "webdavs": 443,
    "gdrive":  0,
    "dropbox": 0,
}

_SCHEME_ICONS: dict[str, str] = {
    "sftp":    "🔐",
    "ftp":     "📂",
    "ftps":    "🔒",
    "smb":     "🖧",
    "webdav":  "🌐",
    "webdavs": "🔐",
    "gdrive":  "☁️",
    "dropbox": "📦",
}



class _EditPanel(QWidget):
    """Form for editing a single connection config."""

    changed = Signal()  # emitted whenever a field changes

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.oauth_worker: Optional[CloudOAuthWorker] = None
        self._working_passwords: dict[str, str] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        title = QLabel(tr("Connection Details"))
        font = QFont()
        font.setBold(True)
        font.setPointSize(11)
        title.setFont(font)
        layout.addWidget(title)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(sep)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText(tr("My Server  (optional — auto-generated if blank)"))
        self.label_row_label = QLabel(tr("Label:"))
        form.addRow(self.label_row_label, self.label_edit)

        self.scheme_combo = QComboBox()
        self.scheme_combo.addItems(list(_SCHEME_DEFAULTS.keys()))
        self.scheme_combo.currentTextChanged.connect(self._on_scheme_changed)
        self.scheme_row_label = QLabel(tr("Protocol:"))
        form.addRow(self.scheme_row_label, self.scheme_combo)

        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText(tr("hostname or IP"))
        self.host_row_label = QLabel(tr("Host:"))
        form.addRow(self.host_row_label, self.host_edit)

        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText(tr("Default"))
        self.port_row_label = QLabel(tr("Port:"))
        form.addRow(self.port_row_label, self.port_edit)

        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText(tr("username"))
        self.user_edit.textChanged.connect(self._on_user_changed)
        self.user_row_label = QLabel(tr("Username:"))
        form.addRow(self.user_row_label, self.user_edit)

        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pass_edit.setPlaceholderText(tr("password (not stored unless 'Remember' is checked)"))
        self.pass_row_label = QLabel(tr("Password:"))
        form.addRow(self.pass_row_label, self.pass_edit)

        key_box = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText(tr("Path to private key (~/.ssh/id_rsa, optional)"))
        self.key_btn = QPushButton(tr("Browse..."))
        self.key_btn.clicked.connect(self._browse_private_key)
        key_box.addWidget(self.key_edit)
        key_box.addWidget(self.key_btn)
        self.key_row_label = QLabel(tr("Private Key:"))
        form.addRow(self.key_row_label, key_box)

        self.path_edit = QLineEdit()
        self.path_edit.setText("/")
        self.path_row_label = QLabel(tr("Remote Path:"))
        form.addRow(self.path_row_label, self.path_edit)

        self.remember_cb = QCheckBox(tr("Remember password (stored in system keychain)"))
        form.addRow("", self.remember_cb)

        # Cloud Drive credentials (placed above OAuth authorization row)
        self.client_id_edit = QLineEdit()
        self.client_id_row_label = QLabel(tr("Client ID:"))
        self.client_secret_edit = QLineEdit()
        self.client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.client_secret_row_label = QLabel(tr("Client Secret:"))
        self.oauth_help_label = QLabel()
        self.oauth_help_label.setOpenExternalLinks(True)

        form.addRow(self.client_id_row_label, self.client_id_edit)
        form.addRow(self.client_secret_row_label, self.client_secret_edit)
        form.addRow("", self.oauth_help_label)

        # OAuth UI components for Cloud Drives (placed as the final row of controls)
        self.oauth_box = QWidget()
        oauth_layout = QHBoxLayout(self.oauth_box)
        oauth_layout.setContentsMargins(0, 0, 0, 0)
        self.oauth_status_label = QLabel(tr("Not Authorized"))
        self.oauth_btn = QPushButton(tr("Log in with Browser..."))
        self.oauth_btn.clicked.connect(self._start_oauth_flow)
        oauth_layout.addWidget(self.oauth_status_label)
        oauth_layout.addWidget(self.oauth_btn)
        oauth_layout.addStretch()
        self.oauth_row_label = QLabel(tr("OAuth:"))
        form.addRow(self.oauth_row_label, self.oauth_box)

        layout.addLayout(form)
        layout.addStretch()

        # Connect signals for live URI preview
        for w in (self.label_edit, self.host_edit, self.port_edit,
                  self.user_edit, self.pass_edit, self.key_edit, self.path_edit,
                  self.client_id_edit, self.client_secret_edit):
            w.textChanged.connect(lambda _: self.changed.emit())
        self.scheme_combo.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.remember_cb.stateChanged.connect(lambda _: self.changed.emit())

        self._on_scheme_changed(self.scheme_combo.currentText())
        self.setEnabled(False)  # disabled until a connection is selected or "New" is clicked

    def _browse_private_key(self) -> None:
        import os
        from PySide6.QtWidgets import QFileDialog
        from atbcmder.utils.path_utils import real_home
        ssh_dir = os.path.join(real_home(), ".ssh")
        start_dir = ssh_dir if os.path.exists(ssh_dir) else real_home()
        path, _ = QFileDialog.getOpenFileName(self, tr("Select SSH Private Key"), start_dir)
        if path:
            self.key_edit.setText(path)

    def _on_scheme_changed(self, scheme: str) -> None:
        is_cloud = (scheme in ("gdrive", "dropbox"))
        is_sftp = (scheme == "sftp")

        default_port = _SCHEME_DEFAULTS.get(scheme, 0)
        # Only auto-fill if port is blank or still a recognisable default
        current = self.port_edit.text().strip()
        known_defaults = {str(v) for v in _SCHEME_DEFAULTS.values() if v}
        if not current or current in known_defaults:
            self.port_edit.setText(str(default_port) if default_port else "")

        self.host_edit.setVisible(not is_cloud)
        self.host_row_label.setVisible(not is_cloud)
        self.port_edit.setVisible(not is_cloud)
        self.port_row_label.setVisible(not is_cloud)
        self.pass_edit.setVisible(not is_cloud)
        self.pass_row_label.setVisible(not is_cloud)
        self.remember_cb.setVisible(not is_cloud)

        self.key_edit.setEnabled(is_sftp)
        self.key_btn.setEnabled(is_sftp)
        self.key_row_label.setEnabled(is_sftp)
        self.key_edit.setVisible(is_sftp)
        self.key_btn.setVisible(is_sftp)
        self.key_row_label.setVisible(is_sftp)

        self.oauth_box.setVisible(is_cloud)
        self.oauth_btn.setVisible(is_cloud)
        self.oauth_row_label.setVisible(is_cloud)
        self.client_id_edit.setVisible(is_cloud)
        self.client_id_row_label.setVisible(is_cloud)
        self.client_secret_edit.setVisible(is_cloud)
        self.client_secret_row_label.setVisible(is_cloud)
        self.oauth_help_label.setVisible(is_cloud)

        if is_cloud:
            self.user_row_label.setText(tr("Account:"))
            self.user_edit.setPlaceholderText(tr("Authorized Account Email"))
            self._update_oauth_status(scheme)
            if scheme == "gdrive":
                self.client_id_row_label.setText(tr("Client ID:"))
                self.client_secret_row_label.setText(tr("Client Secret:"))
                self.client_id_edit.setPlaceholderText(tr("Google OAuth Client ID (or via GOOGLE_CLIENT_ID)"))
                self.client_secret_edit.setPlaceholderText(tr("Google OAuth Client Secret (or via GOOGLE_CLIENT_SECRET)"))
                self.oauth_help_label.setText(
                    tr('<a href="https://console.cloud.google.com/apis/credentials">Create OAuth 2.0 credentials in Google Cloud Console</a>')
                )
                tip = tr(
                    "Open [Google Cloud Console Credentials](https://console.cloud.google.com/apis/credentials);\n"
                    "Ensure Google Drive API is enabled in your project;\n"
                    "Click Create Credentials -> OAuth client ID;\n"
                    "Select Desktop app as Application type;\n"
                    "Copy the generated Client ID and Client Secret.\n\n"
                    "Note: In the browser authorization step, Google will show a security warning. This is normal. Expand options and click 'Continue anyway' to proceed."
                )
                self.oauth_help_label.setToolTip(tip)
                self.client_id_edit.setToolTip(tip)
                self.client_id_row_label.setToolTip(tip)
                self.client_secret_edit.setToolTip(tip)
                self.client_secret_row_label.setToolTip(tip)
                self.oauth_btn.setToolTip(tip)
            elif scheme == "dropbox":
                self.client_id_row_label.setText(tr("App Key:"))
                self.client_secret_row_label.setText(tr("App Secret:"))
                self.client_id_edit.setPlaceholderText(tr("Dropbox App Key (or via DROPBOX_APP_KEY)"))
                self.client_secret_edit.setPlaceholderText(tr("Dropbox App Secret (or via DROPBOX_APP_SECRET)"))
                self.oauth_help_label.setText(
                    tr('<a href="https://www.dropbox.com/developers/apps">Create app in Dropbox App Console</a>')
                )
                tip = tr(
                    "Open [Dropbox App Console](https://www.dropbox.com/developers/apps);\n"
                    "Create an app with Scoped access and Full Dropbox access;\n"
                    "In the Permissions tab, check: files.metadata.read, files.content.read, files.content.write, account_info.read (then click Submit at the bottom);\n"
                    "In the Settings tab, add redirect URI: http://127.0.0.1:53682/callback;\n"
                    "Copy the generated App Key and App Secret."
                )
                self.oauth_help_label.setToolTip(tip)
                self.client_id_edit.setToolTip(tip)
                self.client_id_row_label.setToolTip(tip)
                self.client_secret_edit.setToolTip(tip)
                self.client_secret_row_label.setToolTip(tip)
                self.oauth_btn.setToolTip(tip)
            else:
                self.oauth_help_label.setToolTip("")
                self.client_id_edit.setToolTip("")
                self.client_id_row_label.setToolTip("")
                self.client_secret_edit.setToolTip("")
                self.client_secret_row_label.setToolTip("")
                self.oauth_btn.setToolTip("")

            if not self.client_id_edit.text():
                cid, sec = get_client_credentials(scheme)
                if not is_placeholder_credential(cid):
                    self.client_id_edit.setText(cid)
                    if sec and not is_placeholder_credential(sec):
                        self.client_secret_edit.setText(sec)
        else:
            self.user_row_label.setText(tr("Username:"))
            self.user_edit.setPlaceholderText(tr("username"))
            self.oauth_help_label.setToolTip("")
            self.client_id_edit.setToolTip("")
            self.client_id_row_label.setToolTip("")
            self.client_secret_edit.setToolTip("")
            self.client_secret_row_label.setToolTip("")
            self.oauth_btn.setToolTip("")

        self.changed.emit()

    def _on_user_changed(self, text: str) -> None:
        scheme = self.scheme_combo.currentText()
        if scheme in ("gdrive", "dropbox"):
            self._update_oauth_status(scheme)

    def _update_oauth_status(self, scheme: str) -> None:
        user = self.user_edit.text().strip().lower()
        auth = CloudAuthManager()
        token = auth.load_tokens(scheme, user) if user else None
        if token:
            self.oauth_status_label.setText(tr("✓ Authorized (%s)") % user)
            self.oauth_btn.setText(tr("Re-authorize..."))
        else:
            self.oauth_status_label.setText(tr("Not Authorized"))
            self.oauth_btn.setText(tr("Log in with Browser..."))

    def _start_oauth_flow(self) -> None:
        scheme = self.scheme_combo.currentText()
        custom_cid = self.client_id_edit.text().strip()
        custom_sec = self.client_secret_edit.text().strip()

        cid, sec = get_client_credentials(scheme, custom_cid, custom_sec)
        if is_placeholder_credential(cid):
            if scheme == "gdrive":
                msg = tr(
                    "Google Drive requires a registered OAuth 2.0 Client ID.\n\n"
                    "To authorize access:\n"
                    "1. Visit Google Cloud Console (https://console.cloud.google.com/apis/credentials)\n"
                    "2. Create an OAuth 2.0 Client ID for 'Desktop application'\n"
                    "3. Enable the Google Drive API in your Google Cloud project\n"
                    "4. Enter your Client ID and Client Secret in the fields below (or export GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in your environment)."
                )
            else:
                msg = tr(
                    "Dropbox requires a registered App Key.\n\n"
                    "To authorize access:\n"
                    "1. Visit Dropbox App Console (https://www.dropbox.com/developers/apps)\n"
                    "2. Create an app with 'Scoped access' and 'Full Dropbox' access\n"
                    "3. In the Permissions tab, enable: files.metadata.read, files.content.read, files.content.write, account_info.read, then click Submit at the bottom of the page\n"
                    "4. In the Settings tab, add redirect URI: http://127.0.0.1:53682/callback\n"
                    "5. Enter your App Key and App Secret in the fields below (or export DROPBOX_APP_KEY and DROPBOX_APP_SECRET in your environment)."
                )
            QMessageBox.warning(self, tr("OAuth Credentials Required"), msg)
            self.client_id_edit.setFocus()
            return

        # If a previous OAuth flow is still running, stop it before starting a new one.
        if self.oauth_worker is not None and self.oauth_worker.isRunning():
            self.oauth_worker.quit()
            self.oauth_worker.wait(2000)

        self.oauth_btn.setEnabled(False)
        self.oauth_btn.setText(tr("Waiting for browser authorization..."))
        if scheme == "gdrive":
            self.oauth_status_label.setText(tr("Browser opened. If a security warning appears, expand options and click 'Continue anyway'."))
        elif scheme == "dropbox":
            self.oauth_status_label.setText(tr("Browser opened. Please grant access in your browser to authorize ATBCmder."))
        self.oauth_worker = CloudOAuthWorker(scheme, custom_client_id=cid, custom_client_secret=sec)
        self.oauth_worker.finished_auth.connect(self._on_oauth_finished)
        self.oauth_worker.finished.connect(self.oauth_worker.deleteLater)
        self.oauth_worker.start()

    def _on_oauth_finished(self, success: bool, account: str, error: str) -> None:
        self.oauth_btn.setEnabled(True)
        scheme = self.scheme_combo.currentText()
        if success:
            self.user_edit.setText(account)
            self._update_oauth_status(scheme)
            self.changed.emit()
            QMessageBox.information(self, tr("Authorization Successful"), tr("Successfully authorized account: %s") % account)
        else:
            self._update_oauth_status(scheme)
            QMessageBox.critical(self, tr("Authorization Failed"), error or tr("Authorization was cancelled or timed out."))

    # --- public API ----------------------------------------------------------

    def load(self, conn: ConnectionConfig) -> None:
        self.label_edit.setText(conn.label)
        idx = self.scheme_combo.findText(conn.scheme)
        if idx >= 0:
            self.scheme_combo.setCurrentIndex(idx)
        self.host_edit.setText(conn.host)
        self.port_edit.setText(str(conn.port) if conn.port else "")
        self.user_edit.setText(conn.user)
        # Fetch password lazily from keyring (avoids prompt until actually edited/viewed)
        actual_password = getattr(self, "_cm").get_password(conn.label) if hasattr(self, "_cm") else conn.password
        if not actual_password and conn.label in self._working_passwords:
            actual_password = self._working_passwords[conn.label]
        self.pass_edit.setText(actual_password)
        self.key_edit.setText(getattr(conn, "private_key", "") or "")
        # Fetch cloud credentials lazily from keyring
        cid, sec = getattr(self, "_cm").get_client_credentials(conn.label) if hasattr(self, "_cm") else ("", "")
        if not cid:
            cid = getattr(conn, "custom_client_id", "") or ""
        if not sec:
            sec = getattr(conn, "custom_client_secret", "") or ""
        self.client_id_edit.setText(cid)
        self.client_secret_edit.setText(sec)
        self.path_edit.setText(conn.remote_path or "/")
        self.remember_cb.setChecked(conn.save_password)
        self._on_scheme_changed(conn.scheme)
        self.setEnabled(True)

    def clear(self) -> None:
        self.label_edit.clear()
        self.scheme_combo.setCurrentIndex(0)
        self.host_edit.clear()
        self.port_edit.setText("22")
        self.user_edit.clear()
        self.pass_edit.clear()
        self.key_edit.clear()
        self.client_id_edit.clear()
        self.client_secret_edit.clear()
        self.path_edit.setText("/")
        self.remember_cb.setChecked(False)
        self._on_scheme_changed(self.scheme_combo.currentText())
        self.setEnabled(True)

    def build(self) -> ConnectionConfig:
        port = 0
        if self.port_edit.text().strip().isdigit():
            port = int(self.port_edit.text().strip())
        label = self.label_edit.text().strip()
        scheme = self.scheme_combo.currentText()
        is_cloud = scheme in ("gdrive", "dropbox")

        raw_user = self.user_edit.text().strip()
        user = raw_user.lower() if is_cloud else raw_user

        if not label:
            if is_cloud:
                label = f"{scheme.upper()} ({user})"
            else:
                host = self.host_edit.text().strip()
                label = f"{user}@{host}" if user else f"{scheme}://{host}"

        return ConnectionConfig(
            label=label,
            scheme=scheme,
            host=self.host_edit.text().strip(),
            port=port,
            user=user,
            password=self.pass_edit.text(),
            remote_path=self.path_edit.text().strip() or "/",
            save_password=self.remember_cb.isChecked(),
            private_key=self.key_edit.text().strip(),
            custom_client_id=self.client_id_edit.text().strip(),
            custom_client_secret=self.client_secret_edit.text().strip(),
        )



# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------

class ConnectionManagerDialog(QDialog):
    """
    Full CRUD manager for saved network connections.

    Usage::

        dlg = ConnectionManagerDialog(parent)
        if dlg.exec() and dlg.connect_uri:
            panel.navigate_to(dlg.connect_uri)
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Manage Network Connections"))
        self.resize(820, 520)
        self.connect_uri: str = ""   # set when user clicks "Connect"

        self._cm = ConnectionManager()
        self._current_label: Optional[str] = None   # label of the connection being edited
        self._is_new = False
        self._test_worker: Optional[_TestWorker] = None

        self._build_ui()
        self._populate_list()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter)

        # ---- Left panel: list + action bar ----
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(4)

        lbl = QLabel(tr("Saved Connections"))
        font = QFont()
        font.setBold(True)
        lbl.setFont(font)
        left_layout.addWidget(lbl)

        self._list = QListWidget()
        self._list.setAlternatingRowColors(True)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.currentItemChanged.connect(self._on_list_selection_changed)
        left_layout.addWidget(self._list)

        # Action buttons under the list
        btn_bar = QHBoxLayout()
        self._btn_new = QPushButton(tr("➕ New"))
        self._btn_new.setToolTip(tr("Add a new connection"))
        self._btn_new.clicked.connect(self._on_new)
        btn_bar.addWidget(self._btn_new)

        self._btn_dup = QPushButton(tr("⧉ Duplicate"))
        self._btn_dup.setToolTip(tr("Duplicate selected connection"))
        self._btn_dup.setEnabled(False)
        self._btn_dup.clicked.connect(self._on_duplicate)
        btn_bar.addWidget(self._btn_dup)

        self._btn_delete = QPushButton(tr("🗑 Delete"))
        self._btn_delete.setToolTip(tr("Delete selected connection"))
        self._btn_delete.setEnabled(False)
        self._btn_delete.clicked.connect(self._on_delete)
        btn_bar.addWidget(self._btn_delete)

        left_layout.addLayout(btn_bar)
        splitter.addWidget(left)

        # ---- Right panel: edit form ----
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(4, 0, 0, 0)

        self._edit = _EditPanel()
        self._edit._cm = self._cm
        right_layout.addWidget(self._edit)

        # Action buttons at bottom of form
        action_bar = QHBoxLayout()
        self._btn_test = QPushButton(tr("🔍 Test Connection"))
        self._btn_test.setEnabled(False)
        self._btn_test.clicked.connect(self._on_test)
        action_bar.addWidget(self._btn_test)

        action_bar.addStretch()

        self._btn_save = QPushButton(tr("💾 Save"))
        self._btn_save.setToolTip(tr("Save changes to this connection"))
        self._btn_save.setEnabled(False)
        self._btn_save.clicked.connect(self._on_save)
        action_bar.addWidget(self._btn_save)

        self._btn_connect = QPushButton(tr("🔗 Connect"))
        self._btn_connect.setToolTip(tr("Save and connect to this server"))
        self._btn_connect.setEnabled(False)
        self._btn_connect.setDefault(True)
        self._btn_connect.clicked.connect(self._on_connect)
        action_bar.addWidget(self._btn_connect)

        self._btn_cancel = QPushButton(tr("Close"))
        self._btn_cancel.clicked.connect(self.reject)
        action_bar.addWidget(self._btn_cancel)

        right_layout.addLayout(action_bar)
        splitter.addWidget(right)

        splitter.setSizes([260, 540])

        # Track edits to enable Save button
        self._edit.changed.connect(self._on_form_changed)

    # ------------------------------------------------------------------
    # List population
    # ------------------------------------------------------------------

    def _populate_list(self, select_label: Optional[str] = None) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        conns = self._cm.list_connections()
        for conn in conns:
            icon = _SCHEME_ICONS.get(conn.scheme, "🔌")
            item = QListWidgetItem(f"{icon}  {conn.label}")
            item.setData(Qt.ItemDataRole.UserRole, conn.label)
            item.setToolTip(conn.uri)
            self._list.addItem(item)
        self._list.blockSignals(False)

        if select_label:
            for i in range(self._list.count()):
                if self._list.item(i).data(Qt.ItemDataRole.UserRole) == select_label:
                    self._list.setCurrentRow(i)
                    break
        elif self._list.count() > 0:
            self._list.setCurrentRow(0)
        else:
            self._edit.setEnabled(False)
            self._set_buttons_enabled(False)

    def _set_buttons_enabled(self, has_selection: bool) -> None:
        self._btn_dup.setEnabled(has_selection)
        self._btn_delete.setEnabled(has_selection)
        self._btn_test.setEnabled(has_selection or self._is_new)
        self._btn_save.setEnabled(has_selection or self._is_new)
        self._btn_connect.setEnabled(has_selection or self._is_new)

    # ------------------------------------------------------------------
    # Slots: list
    # ------------------------------------------------------------------

    def _on_list_selection_changed(
        self,
        current: Optional[QListWidgetItem],
        previous: Optional[QListWidgetItem],
    ) -> None:
        if current is None:
            self._current_label = None
            self._is_new = False
            self._edit.setEnabled(False)
            self._set_buttons_enabled(False)
            return

        label = current.data(Qt.ItemDataRole.UserRole)
        conn = self._cm.get_connection(label)
        if conn:
            self._current_label = label
            self._is_new = False
            self._edit.load(conn)
            self._set_buttons_enabled(True)

    def _on_form_changed(self) -> None:
        self._btn_save.setEnabled(True)
        self._btn_connect.setEnabled(True)
        self._btn_test.setEnabled(True)

    # ------------------------------------------------------------------
    # Slots: CRUD
    # ------------------------------------------------------------------

    def _on_new(self) -> None:
        self._current_label = None
        self._is_new = True
        self._edit.clear()
        self._list.clearSelection()
        self._set_buttons_enabled(True)

    def _on_duplicate(self) -> None:
        if self._current_label is None:
            return
        conn = self._cm.get_connection(self._current_label)
        if conn is None:
            return
        # Build a unique label
        base = f"{conn.label} (copy)"
        label = base
        counter = 2
        while self._cm.get_connection(label) is not None:
            label = f"{base} {counter}"
            counter += 1
        import dataclasses
        dup = dataclasses.replace(conn, label=label)
        self._cm.add_connection(dup)
        self._populate_list(select_label=label)

    def _on_delete(self) -> None:
        if self._current_label is None:
            return
        reply = QMessageBox.question(
            self,
            tr("Delete Connection"),
            tr("Delete connection '%s'?") % self._current_label,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if self._current_label in self._edit._working_passwords:
            del self._edit._working_passwords[self._current_label]
        self._cm.delete_connection(self._current_label)
        self._current_label = None
        self._is_new = False
        self._populate_list()

    def _validate_config(self, cfg: ConnectionConfig) -> bool:
        if cfg.scheme in ("gdrive", "dropbox"):
            if not cfg.user:
                QMessageBox.warning(self, tr("Account Required"), tr("Please log in with browser to authorize your account before connecting."))
                return False
            auth = CloudAuthManager()
            if not auth.load_tokens(cfg.scheme, cfg.user):
                QMessageBox.warning(self, tr("Not Authorized"), tr("No authorization token found for %s. Please click 'Log in with Browser...'.") % cfg.user)
                return False
            return True

        if not cfg.host:
            QMessageBox.warning(self, tr("Validation"), tr("Host is required."))
            return False
        if cfg.scheme == "smb":
            path_parts = [p for p in cfg.remote_path.split('/') if p]
            if not path_parts:
                QMessageBox.warning(
                    self,
                    tr("Share Name Required"),
                    tr("SMB connection requires a share name in Remote Path.\nExample: /NASPool or /share")
                )
                return False
        return True

    def _save_current_config(self, show_message: bool = False) -> bool:
        cfg = self._edit.build()
        if not self._validate_config(cfg):
            return False
        if cfg.password:
            self._edit._working_passwords[cfg.label] = cfg.password
        if self._is_new:
            if self._cm.get_connection(cfg.label) is not None:
                QMessageBox.warning(
                    self, tr("Validation"),
                    tr("A connection named '%s' already exists.\nUse a different label.") % cfg.label
                )
                return False
            self._cm.add_connection(cfg)
            self._is_new = False
            self._current_label = cfg.label
        else:
            # Label may have changed
            old_label = self._current_label
            if old_label and old_label != cfg.label:
                # Check new label doesn't clash with another existing connection
                existing = self._cm.get_connection(cfg.label)
                if existing is not None:
                    QMessageBox.warning(
                        self, tr("Validation"),
                        tr("A connection named '%s' already exists.\nUse a different label.") % cfg.label
                    )
                    return False
                if old_label in self._edit._working_passwords:
                    self._edit._working_passwords[cfg.label] = self._edit._working_passwords.pop(old_label)
            self._cm.update_connection(old_label or cfg.label, cfg)
            self._current_label = cfg.label
        self._populate_list(select_label=self._current_label)
        if show_message:
            QMessageBox.information(self, tr("Saved"), tr("Connection '%s' saved.") % cfg.label)
        return True

    def _on_save(self) -> None:
        self._save_current_config(show_message=True)

    # ------------------------------------------------------------------
    # Slots: test / connect
    # ------------------------------------------------------------------

    def _on_test(self) -> None:
        cfg = self._edit.build()
        if not self._validate_config(cfg):
            return
        self._btn_test.setEnabled(False)
        self._btn_test.setText(tr("Testing…"))
        self._test_worker = _TestWorker(
            cfg.uri,
            cfg.password,
            private_key=cfg.private_key,
            custom_client_id=cfg.custom_client_id,
            custom_client_secret=cfg.custom_client_secret,
            parent_widget=self,
        )
        self._test_worker.done.connect(self._on_test_done)
        self._test_worker.start()

    def _on_test_done(self, success: bool, message: str) -> None:
        self._btn_test.setEnabled(True)
        self._btn_test.setText(tr("🔍 Test Connection"))
        if success:
            QMessageBox.information(self, tr("Test Result"), message)
        else:
            QMessageBox.critical(self, tr("Test Result"), tr("Failed: %s") % message)

    def _on_connect(self) -> None:
        cfg = self._edit.build()
        if not self._validate_config(cfg):
            return
        if not self._save_current_config(show_message=False):
            return
        from ..vfs.session_cache import VFSSessionCache
        # Register temp password if not saving
        if not cfg.save_password and cfg.password:
            VFSSessionCache.register_temp_password(cfg.uri, cfg.password)
        if cfg.private_key:
            VFSSessionCache.register_temp_private_key(cfg.uri, cfg.private_key)
        if cfg.custom_client_id:
            VFSSessionCache.register_temp_client_credentials(cfg.uri, cfg.custom_client_id, cfg.custom_client_secret)
        self.connect_uri = cfg.uri
        self.accept()

    def closeEvent(self, event) -> None:
        """Stop running OAuth worker on dialog close to prevent loopback server leak."""
        if hasattr(self, "_edit") and self._edit.oauth_worker is not None and self._edit.oauth_worker.isRunning():
            self._edit.oauth_worker.quit()
            self._edit.oauth_worker.wait(2000)
        super().closeEvent(event)

