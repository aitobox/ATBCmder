"""
Dialog to input network connection details.
"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QComboBox, QCheckBox, QPushButton, QMessageBox, QDialogButtonBox, QWidget
)
from PySide6.QtGui import QDesktopServices
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal, QUrl

from ..vfs.registry import create_driver
from ..vfs.base_network import parse_vfs_url
from ..vfs.cloud_auth import CloudAuthManager, get_client_credentials, is_placeholder_credential
from ..core.i18n import tr


def _make_sftp_host_key_callback(parent_widget=None):
    """
    Return a host_key_callback suitable for SFTPVFS that shows a Qt
    confirmation dialog for unknown SSH host keys (TOFU flow).

    The returned callable must be called from the **main thread** because
    Qt dialogs can only be created there.  ConnectionTestWorker runs in a
    background thread, so it uses a blocking inter-thread signal instead
    (see _HostKeyConfirmSignal below).
    """
    def callback(hostname: str, fingerprint: str, key_type: str) -> bool:
        msg = tr(
            "The authenticity of host '{host}' cannot be established.\n\n"
            "Key type: {key_type}\n"
            "Fingerprint: {fp}\n\n"
            "Do you want to connect and trust this host?\n"
            "The key will be saved to ~/.ssh/known_hosts."
        ).format(host=hostname, key_type=key_type, fp=fingerprint)
        ret = QMessageBox.question(
            parent_widget,
            tr("Unknown SSH Host Key"),
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return ret == QMessageBox.StandardButton.Yes

    return callback


class ConnectionTestWorker(QThread):
    finished_test = Signal(bool, str)
    # Signal emitted from background thread to ask the main thread whether
    # to accept an unknown SSH host key.  The main thread handles it
    # synchronously via a blocking connection and stores the answer in
    # self._host_key_decision before setting self._host_key_event.
    _host_key_confirm = Signal(str, str, str)   # hostname, fingerprint, key_type

    def __init__(
        self,
        uri: str,
        password: str,
        private_key: str = "",
        custom_client_id: str = "",
        custom_client_secret: str = "",
        parent_widget=None,
    ):
        super().__init__()
        self.uri = uri
        self.password = password
        self.private_key = private_key
        self.custom_client_id = custom_client_id
        self.custom_client_secret = custom_client_secret
        self._parent_widget = parent_widget
        self._host_key_decision: bool = False

        # Wire up cross-thread host-key confirmation using a threading.Event
        # so the worker thread can block while the main thread shows the dialog.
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
        # BlockingQueuedConnection makes this return only after the slot has run,
        # so we don't need to wait on the event explicitly.  The event is kept
        # as a safety net in case the connection type changes in future.
        self._host_key_event.wait(timeout=300)  # 5-minute timeout
        return self._host_key_decision

    def run(self):
        url_obj = parse_vfs_url(self.uri)
        if not url_obj:
            self.finished_test.emit(False, tr("Invalid URI"))
            return

        if self.password:
            url_obj.password = self.password

        kwargs = {}
        if url_obj.scheme == "sftp":
            kwargs["host_key_callback"] = self._host_key_callback
            if self.private_key:
                kwargs["private_key"] = self.private_key
        elif url_obj.scheme in ("gdrive", "dropbox"):
            if self.custom_client_id:
                kwargs["custom_client_id"] = self.custom_client_id
            if self.custom_client_secret:
                kwargs["custom_client_secret"] = self.custom_client_secret

        driver = create_driver(url_obj, **kwargs)
        if not driver:
            self.finished_test.emit(False, tr("No driver found for scheme: %s") % url_obj.scheme)
            return

        try:
            success = driver.connect()
            if success:
                self.finished_test.emit(True, tr("Connection successful ✓"))
            else:
                err_msg = getattr(driver, "last_error", "") or tr("Connection failed")
                self.finished_test.emit(False, err_msg)
        except Exception as e:
            self.finished_test.emit(False, str(e))
        finally:
            if driver and driver.is_connected:
                driver.close()


from ..vfs.connection_manager import ConnectionConfig, ConnectionManager


class CloudOAuthWorker(QThread):
    finished_auth = Signal(bool, str, str)  # success, account_id, error_msg

    def __init__(self, provider: str, custom_client_id: str = "", custom_client_secret: str = ""):
        super().__init__()
        self.provider = provider
        self.custom_client_id = custom_client_id
        self.custom_client_secret = custom_client_secret
        self._auth = CloudAuthManager()

    def run(self):
        import uuid
        try:
            state = uuid.uuid4().hex
            fixed_port = 53682 if self.provider == "dropbox" else 0
            server_info = self._auth.create_loopback_server(state=state, timeout=300, port=fixed_port)
            port = server_info["port"]
            redirect_uri = f"http://127.0.0.1:{port}/callback"

            auth_url = self._auth.get_auth_url(
                self.provider,
                redirect_uri=redirect_uri,
                state=state,
                custom_client_id=self.custom_client_id,
                custom_client_secret=self.custom_client_secret,
            )
            QDesktopServices.openUrl(QUrl(auth_url))

            callback_data = self._auth.wait_for_callback(server_info)
            if not callback_data or "code" not in callback_data:
                error = callback_data.get("error", tr("Authorization timed out or was cancelled.")) if callback_data else tr("Authorization timed out or was cancelled.")
                self.finished_auth.emit(False, "", error)
                return

            code = callback_data["code"]
            tokens = self._auth.exchange_code(
                self.provider,
                code=code,
                redirect_uri=redirect_uri,
                custom_client_id=self.custom_client_id,
                custom_client_secret=self.custom_client_secret,
            )
            account = tokens.get("account_id") or tokens.get("email") or "account"
            refresh_token = tokens.get("refresh_token") or ""
            if not refresh_token:
                self.finished_auth.emit(
                    False,
                    "",
                    tr(
                        "Authorization failed: no refresh token received. "
                        "Ensure the OAuth app is configured for offline access "
                        "(access_type=offline for Google, token_access_type=offline for Dropbox)."
                    ),
                )
                return
            self._auth.save_tokens(self.provider, account, refresh_token)
            self.finished_auth.emit(True, account, "")
        except Exception as ex:
            self.finished_auth.emit(False, "", str(ex))


class NetworkConnectionDialog(QDialog):
    def __init__(self, parent=None, conn: ConnectionConfig = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Connect to Network Server"))
        self.conn_manager = ConnectionManager()
        self.result_url = ""
        self.save_connection = False
        self.oauth_worker: Optional[CloudOAuthWorker] = None

        layout = QVBoxLayout(self)

        form = QFormLayout()
        from .typography import configure_form
        configure_form(form)

        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText(tr("My Server (optional)"))

        self.scheme_combo = QComboBox()
        self.scheme_combo.addItems(["ftp", "ftps", "sftp", "smb", "webdav", "webdavs", "gdrive", "dropbox"])
        self.scheme_combo.currentTextChanged.connect(self._on_scheme_changed)

        self.host_edit = QLineEdit()
        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText(tr("Default"))
        
        self.user_edit = QLineEdit()
        self.user_edit.textChanged.connect(self._on_user_changed)
        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)

        key_box = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText(tr("Path to private key (~/.ssh/id_rsa, optional)"))
        self.key_btn = QPushButton(tr("Browse..."))
        self.key_btn.clicked.connect(self._browse_private_key)
        key_box.addWidget(self.key_edit)
        key_box.addWidget(self.key_btn)
        self.key_row_label = QLabel(tr("Private Key:"))

        # OAuth UI components for Cloud Drives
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

        self.client_id_edit = QLineEdit()
        self.client_id_row_label = QLabel(tr("Client ID:"))
        self.client_secret_edit = QLineEdit()
        self.client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.client_secret_row_label = QLabel(tr("Client Secret:"))
        self.oauth_help_label = QLabel()
        self.oauth_help_label.setOpenExternalLinks(True)

        self.path_edit = QLineEdit()
        self.path_edit.setText("/")
        
        self.remember_cb = QCheckBox(tr("Remember password"))

        self.label_row_label = QLabel(tr("Label:"))
        self.scheme_row_label = QLabel(tr("Protocol:"))
        self.host_row_label = QLabel(tr("Host:"))
        self.port_row_label = QLabel(tr("Port:"))
        self.user_row_label = QLabel(tr("Username:"))
        self.pass_row_label = QLabel(tr("Password:"))
        self.path_row_label = QLabel(tr("Remote Path:"))

        form.addRow(self.label_row_label, self.label_edit)
        form.addRow(self.scheme_row_label, self.scheme_combo)
        form.addRow(self.host_row_label, self.host_edit)
        form.addRow(self.port_row_label, self.port_edit)
        form.addRow(self.user_row_label, self.user_edit)
        form.addRow(self.pass_row_label, self.pass_edit)
        form.addRow(self.key_row_label, key_box)
        form.addRow(self.path_row_label, self.path_edit)
        form.addRow("", self.remember_cb)
        form.addRow(self.client_id_row_label, self.client_id_edit)
        form.addRow(self.client_secret_row_label, self.client_secret_edit)
        form.addRow("", self.oauth_help_label)
        form.addRow(self.oauth_row_label, self.oauth_box)

        layout.addLayout(form)
        self._on_scheme_changed(self.scheme_combo.currentText())

        btn_layout = QHBoxLayout()
        self.test_btn = QPushButton(tr("Test Connection"))
        self.test_btn.clicked.connect(self.test_connection)
        
        self.save_btn = QPushButton(tr("Save Connection"))
        self.save_btn.clicked.connect(self.do_save_connection)

        self.connect_btn = QPushButton(tr("Connect"))
        self.connect_btn.clicked.connect(self.do_connect)
        self.connect_btn.setDefault(True)
        
        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.clicked.connect(self.reject)

        btn_layout.addWidget(self.test_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.save_btn)
        btn_layout.addWidget(self.connect_btn)
        btn_layout.addWidget(self.cancel_btn)

        layout.addLayout(btn_layout)

        if conn:
            self.load_conn(conn)

    def _on_scheme_changed(self, scheme: str):
        is_cloud = (scheme in ("gdrive", "dropbox"))
        is_sftp = (scheme == "sftp")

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
            self.user_edit.setPlaceholderText("")
            self.oauth_help_label.setToolTip("")
            self.client_id_edit.setToolTip("")
            self.client_id_row_label.setToolTip("")
            self.client_secret_edit.setToolTip("")
            self.client_secret_row_label.setToolTip("")
            self.oauth_btn.setToolTip("")

    def _on_user_changed(self, text: str):
        scheme = self.scheme_combo.currentText()
        if scheme in ("gdrive", "dropbox"):
            self._update_oauth_status(scheme)

    def _update_oauth_status(self, scheme: str):
        user = self.user_edit.text().strip()
        auth = CloudAuthManager()
        token = auth.load_tokens(scheme, user) if user else None
        if token:
            self.oauth_status_label.setText(tr("✓ Authorized (%s)") % user)
            self.oauth_btn.setText(tr("Re-authorize..."))
        else:
            self.oauth_status_label.setText(tr("Not Authorized"))
            self.oauth_btn.setText(tr("Log in with Browser..."))

    def _start_oauth_flow(self):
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
        # Automatically schedule Qt object deletion after the thread finishes.
        self.oauth_worker.finished.connect(self.oauth_worker.deleteLater)
        self.oauth_worker.start()

    def _on_oauth_finished(self, success: bool, account: str, error: str):
        self.oauth_btn.setEnabled(True)
        scheme = self.scheme_combo.currentText()
        if success:
            self.user_edit.setText(account)
            self._update_oauth_status(scheme)
            try:
                from atbcmder.vfs.session_cache import vfs_session_cache
                vfs_session_cache.close(f"{scheme}://{account}")
            except Exception:
                pass
            QMessageBox.information(self, tr("Authorization Successful"), tr("Successfully authorized account: %s") % account)
        else:
            self._update_oauth_status(scheme)
            QMessageBox.critical(self, tr("Authorization Failed"), error or tr("Authorization was cancelled or timed out."))

    def _browse_private_key(self):
        import os
        from PySide6.QtWidgets import QFileDialog
        from atbcmder.utils.path_utils import real_home
        ssh_dir = os.path.join(real_home(), ".ssh")
        start_dir = ssh_dir if os.path.exists(ssh_dir) else real_home()
        path, _ = QFileDialog.getOpenFileName(self, tr("Select SSH Private Key"), start_dir)
        if path:
            self.key_edit.setText(path)

    def load_conn(self, conn: ConnectionConfig):
        self.label_edit.setText(conn.label)
        self.scheme_combo.setCurrentText(conn.scheme)
        self.host_edit.setText(conn.host)
        if conn.port:
            self.port_edit.setText(str(conn.port))
        self.user_edit.setText(conn.user)
        try:
            from atbcmder.vfs.connection_manager import ConnectionManager
            cm = ConnectionManager()
            actual_password = cm.get_password(conn.label) or conn.password
            cid, sec = cm.get_client_credentials(conn.label)
        except Exception:
            actual_password = conn.password
            cid, sec = "", ""

        self.pass_edit.setText(actual_password)
        self.key_edit.setText(getattr(conn, "private_key", "") or "")
        self.client_id_edit.setText(cid or getattr(conn, "custom_client_id", "") or "")
        self.client_secret_edit.setText(sec or getattr(conn, "custom_client_secret", "") or "")
        self.path_edit.setText(conn.remote_path)
        self.remember_cb.setChecked(conn.save_password)
        self._on_scheme_changed(conn.scheme)

    def build_config(self) -> ConnectionConfig:
        port = 0
        if self.port_edit.text().strip().isdigit():
            port = int(self.port_edit.text().strip())

        label = self.label_edit.text().strip()
        scheme = self.scheme_combo.currentText()
        is_cloud = scheme in ("gdrive", "dropbox")

        # Normalize cloud account email: strip whitespace and lowercase so
        # the Keychain key always matches regardless of how the user typed it.
        raw_user = self.user_edit.text().strip()
        user = raw_user.lower() if is_cloud else raw_user

        if not label:
            if is_cloud:
                label = f"{scheme.upper()} ({user})"
            else:
                label = f"{user}@{self.host_edit.text()}"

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
            QMessageBox.warning(self, tr("Error"), tr("Host is required."))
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

    def test_connection(self):
        cfg = self.build_config()
        if not self._validate_config(cfg):
            return

        self.test_btn.setEnabled(False)
        self.test_btn.setText(tr("Testing..."))
        
        self.test_worker = ConnectionTestWorker(
            cfg.uri,
            cfg.password,
            private_key=cfg.private_key,
            custom_client_id=cfg.custom_client_id,
            custom_client_secret=cfg.custom_client_secret,
            parent_widget=self,
        )
        self.test_worker.finished_test.connect(self._on_test_finished)
        self.test_worker.start()

    def _on_test_finished(self, success: bool, message: str):
        self.test_btn.setEnabled(True)
        self.test_btn.setText(tr("Test Connection"))
        if success:
            QMessageBox.information(self, tr("Test"), message)
        else:
            QMessageBox.critical(self, tr("Test"), tr("Connection failed: %s") % message)

    def do_save_connection(self):
        cfg = self.build_config()
        if not self._validate_config(cfg):
            return

        existing = self.conn_manager.get_connection(cfg.label)
        if existing:
            self.conn_manager.update_connection(cfg.label, cfg)
        else:
            self.conn_manager.add_connection(cfg)
        QMessageBox.information(self, tr("Saved"), tr("Connection '%s' saved.") % cfg.label)

    def do_connect(self):
        cfg = self.build_config()
        if not self._validate_config(cfg):
            return
            
        self.result_url = cfg.uri
        from ..vfs.session_cache import VFSSessionCache
        if not cfg.save_password and cfg.password:
            VFSSessionCache.register_temp_password(cfg.uri, cfg.password)
        if cfg.private_key:
            VFSSessionCache.register_temp_private_key(cfg.uri, cfg.private_key)
        if cfg.custom_client_id:
            VFSSessionCache.register_temp_client_credentials(cfg.uri, cfg.custom_client_id, cfg.custom_client_secret)
            
        super().accept()

    def closeEvent(self, event) -> None:
        """Stop the OAuth worker thread (and its loopback server) on dialog close.

        Without this, closing the dialog mid-OAuth flow would leave the loopback
        HTTP server running for up to 5 minutes (the configured timeout).
        """
        if self.oauth_worker is not None and self.oauth_worker.isRunning():
            self.oauth_worker.quit()
            self.oauth_worker.wait(2000)
        super().closeEvent(event)

