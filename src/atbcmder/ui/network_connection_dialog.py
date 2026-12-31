"""
Dialog to input network connection details.
"""
from __future__ import annotations

import logging
import re
import socket
import threading
from typing import Any, Optional

import shiboken6
from PySide6.QtCore import Qt, QThread, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QIntValidator
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QComboBox, QCheckBox, QPushButton, QMessageBox, QWidget, QGroupBox,
    QSpinBox,
)

from ..vfs.registry import create_driver
from ..vfs.base_network import parse_vfs_url
from ..vfs.cloud_auth import (
    CloudAuthManager,
    generate_pkce_pair,
    get_client_credentials,
    is_placeholder_credential,
)
from ..vfs.connection_manager import ConnectionConfig, ConnectionManager, CredentialStoreError
from ..core.i18n import safe_tr, tr
from ..core.theme_metrics import insets, space
from ..utils.path_utils import expand_user
from ..utils.qt_utils import delete_thread_when_finished, retire_cancelled_thread
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from .main_window_support import _safe_delete_later
from .in_window_feedback import notify_in_window

logger = logging.getLogger(__name__)


_STOP_WAIT_MS = 250


def _strip_markdown_links(text: str) -> str:
    """Convert raw ``[label](url)`` Markdown links in tooltips to ``label (url)``."""
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)


def _disconnect_signal_quietly(signal, slot=None) -> None:
    try:
        if slot is not None:
            signal.disconnect(slot)
        else:
            signal.disconnect()
    except (RuntimeError, TypeError):
        pass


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

def available_schemes() -> list[str]:
    """Schemes the connect form offers here: SMB mounting is macOS-only in v1."""
    from atbcmder.platform.capabilities import feature_available
    return [s for s in _SCHEME_DEFAULTS if s != "smb" or feature_available("smb_mount")]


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


def use_saved_credentials(
    cfg: ConnectionConfig, previous: Optional[ConnectionConfig], *, password_is_new: bool = True,
) -> None:
    """Stop using older credentials of this session for the account of *cfg*, which was just saved.

    Only what changed is replaced: the user may have entered a newer password or key since
    *previous*, the connection as it was saved before. Without *password_is_new* the password
    is the one stored in *previous*, which is news only for another account.
    """
    from ..vfs.session_cache import VFSSessionCache
    from ..vfs.vfs_manager import _credentials_match
    if previous is not None and not _credentials_match(
        previous.scheme, previous.host, previous.user, previous.port, cfg.scheme, cfg.host, cfg.user, cfg.port,
    ):
        previous = None
    if cfg.password and (password_is_new or previous is None):
        VFSSessionCache.register_temp_password(cfg.uri, cfg.password, only_replace=True)
    if cfg.private_key != (previous.private_key if previous else ""):
        VFSSessionCache.register_temp_private_key(cfg.uri, cfg.private_key, only_replace=True)


def use_saved_options(cfg: ConnectionConfig, before: dict[str, Any]) -> None:
    """Let an open connection to the server of *cfg*, which was just saved, use changed options.

    *before* is ``VFSSessionCache.live_options(cfg.uri)`` from before it was saved. If the options
    differ now, the next operation opens a new connection. Call :func:`use_saved_credentials`
    first, as it looks at the open connection.
    """
    from ..vfs.session_cache import VFSSessionCache
    from ..vfs.vfs_manager import _resolve_password
    if VFSSessionCache.live_options(cfg.uri) == before:
        return
    VFSSessionCache.stop_reusing(cfg.uri)
    # Without "Remember password", perhaps only the open connection still knew it.
    if cfg.password and not _resolve_password(cfg.scheme, cfg.host, cfg.user, cfg.port):
        VFSSessionCache.register_temp_password(cfg.uri, cfg.password)


class ConnectionTestWorker(QThread):
    finished_test = Signal(bool, str)
    _host_key_confirm = Signal(str, str, str)   # hostname, fingerprint, key_type

    def __init__(
        self,
        uri: str,
        password: str,
        private_key: str = "",
        custom_client_id: str = "",
        custom_client_secret: str = "",
        verify_ssl: bool = True,
        passive_mode: bool = True,
        encoding: str = "utf-8",
        timeout: int = 15,
        parent_widget=None,
    ):
        super().__init__()
        self.uri = uri
        self.password = password
        self.private_key = private_key
        self.custom_client_id = custom_client_id
        self.custom_client_secret = custom_client_secret
        self.verify_ssl = verify_ssl
        self.passive_mode = passive_mode
        self.encoding = encoding
        self.timeout = timeout
        self._parent_widget = parent_widget
        self._host_key_decision: bool = False
        self._cancelled = False
        self._active_host_key_msg: Optional[QMessageBox] = None

        self._host_key_event = threading.Event()
        self._host_key_confirm.connect(self._on_host_key_confirm_main, Qt.ConnectionType.QueuedConnection)

    def cancel(self) -> None:
        self._cancelled = True
        self._host_key_decision = False
        self._host_key_event.set()
        msg = self._active_host_key_msg
        if msg is not None and shiboken6.isValid(msg):
            self._active_host_key_msg = None
            msg.reject()
        self.requestInterruption()

    def _on_host_key_confirm_main(self, hostname: str, fingerprint: str, key_type: str) -> None:
        """Runs on main thread. Shows dialog, stores answer, signals worker."""
        if self._cancelled or (self._parent_widget is not None and not shiboken6.isValid(self._parent_widget)):
            self._host_key_decision = False
            self._host_key_event.set()
            return
        msg_text = tr(
            "The authenticity of host '{host}' cannot be established.\n\n"
            "Key type: {key_type}\n"
            "Fingerprint: {fp}\n\n"
            "Do you want to connect and trust this host?\n"
            "The key will be saved to ~/.ssh/known_hosts."
        ).format(host=hostname, key_type=key_type, fp=fingerprint)
        box = QMessageBox(self._parent_widget)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("Unknown SSH Host Key"))
        box.setText(msg_text)
        yes_btn = box.addButton(QMessageBox.StandardButton.Yes)
        no_btn = box.addButton(QMessageBox.StandardButton.No)
        box.setDefaultButton(no_btn)
        self._active_host_key_msg = box
        try:
            box.exec()
        finally:
            if self._active_host_key_msg is box:
                self._active_host_key_msg = None
        self._host_key_decision = (not self._cancelled and box.clickedButton() == yes_btn)
        _safe_delete_later(box)
        self._host_key_event.set()

    def _host_key_callback(self, hostname: str, fingerprint: str, key_type: str) -> bool:
        """Called from worker thread. Delegates decision to main thread via signal."""
        if self._cancelled:
            return False
        self._host_key_event.clear()
        self._host_key_confirm.emit(hostname, fingerprint, key_type)
        waited = 0.0
        while not self._cancelled and waited < 300.0:
            if self._host_key_event.wait(timeout=0.5):
                break
            waited += 0.5
        return False if self._cancelled else self._host_key_decision

    def run(self):
        if self._cancelled:
            return
        url_obj = parse_vfs_url(self.uri)
        if not url_obj:
            if not self._cancelled:
                self.finished_test.emit(False, tr("Invalid URI"))
            return

        if self.password:
            url_obj.password = self.password

        kwargs = {}
        if url_obj.scheme in ("ftps", "webdavs"):
            kwargs["verify_ssl"] = self.verify_ssl
        if url_obj.scheme in ("ftp", "ftps"):
            kwargs["passive"] = self.passive_mode
            kwargs["encoding"] = self.encoding
        if url_obj.scheme not in ("gdrive", "dropbox"):
            kwargs["timeout"] = self.timeout

        if url_obj.scheme == "sftp":
            kwargs["host_key_callback"] = self._host_key_callback
            if self.private_key:
                kwargs["private_key"] = self.private_key
        elif url_obj.scheme in ("gdrive", "dropbox"):
            if self.custom_client_id:
                kwargs["custom_client_id"] = self.custom_client_id
            if self.custom_client_secret:
                kwargs["custom_client_secret"] = self.custom_client_secret

        driver = None
        try:
            driver = create_driver(url_obj, **kwargs)
            if not driver:
                if not self._cancelled:
                    self.finished_test.emit(False, safe_tr("No driver found for scheme: %s", url_obj.scheme))
                return
            if self._cancelled:
                return
            success = driver.connect()
            if self._cancelled:
                return
            if success:
                self.finished_test.emit(True, tr("Connection successful ✓"))
            else:
                err_msg = getattr(driver, "last_error", "") or tr("Connection failed")
                self.finished_test.emit(False, err_msg)
        except Exception as e:
            if not self._cancelled:
                self.finished_test.emit(False, str(e))
        finally:
            if driver and driver.is_connected:
                driver.close()


class CloudOAuthWorker(QThread):
    finished_auth = Signal(bool, str, str)  # success, account_id, error_msg

    def __init__(self, provider: str, custom_client_id: str = "", custom_client_secret: str = ""):
        super().__init__()
        self.provider = provider
        self.custom_client_id = custom_client_id
        self.custom_client_secret = custom_client_secret
        self._auth = CloudAuthManager()
        self._cancelled = False
        self._server_lock = threading.Lock()
        self._server_info: Optional[dict] = None

    def cancel(self) -> None:
        self._cancelled = True
        self.requestInterruption()
        with self._server_lock:
            info = self._server_info
        if info is not None:
            result_box = info.get("result_box")
            if isinstance(result_box, dict):
                result_box.setdefault("error", tr("Authorization was cancelled or timed out."))
            port = info.get("port")
            if port:
                try:
                    with socket.create_connection(("127.0.0.1", int(port)), timeout=0.2):
                        pass
                except OSError:  # Wake-up poke only; the server may already be down.
                    pass
            server = info.get("server")
            if server is not None and hasattr(server, "server_close"):
                try:
                    server.server_close()
                except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                    logger.debug("Failed to close OAuth callback server: %s", exc)

    def run(self):
        import uuid
        server_info = None
        try:
            if self._cancelled:
                return
            state = uuid.uuid4().hex
            fixed_port = 53682 if self.provider == "dropbox" else 0
            server_info = self._auth.create_loopback_server(state=state, timeout=300, port=fixed_port)
            with self._server_lock:
                self._server_info = server_info
            if self._cancelled:
                return
            port = server_info["port"]
            redirect_uri = f"http://127.0.0.1:{port}/callback"
            code_verifier, code_challenge = generate_pkce_pair()

            auth_url = self._auth.get_auth_url(
                self.provider,
                redirect_uri=redirect_uri,
                state=state,
                custom_client_id=self.custom_client_id,
                custom_client_secret=self.custom_client_secret,
                code_challenge=code_challenge,
            )
            if self._cancelled:
                return
            QDesktopServices.openUrl(QUrl(auth_url))

            callback_data = self._auth.wait_for_callback(server_info)
            if self._cancelled:
                return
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
                code_verifier=code_verifier,
            )
            if self._cancelled:
                return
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
            if not self._cancelled:
                self.finished_auth.emit(True, account, "")
        except Exception as ex:
            if not self._cancelled:
                self.finished_auth.emit(False, "", str(ex))
        finally:
            with self._server_lock:
                self._server_info = None
            if server_info is not None:
                server = server_info.get("server")
                if server is not None and hasattr(server, "server_close"):
                    try:
                        server.server_close()
                    except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                        logger.debug("Failed to close OAuth callback server during cancel: %s", exc)


def _retire_oauth_holder(holder: list[CloudOAuthWorker]) -> None:
    """Safely cancel and retire any OAuth worker recorded in *holder*."""
    while holder:
        worker = holder.pop()
        if not shiboken6.isValid(worker):
            continue
        _disconnect_signal_quietly(worker.finished_auth)
        if hasattr(worker, "cancel"):
            worker.cancel()
        retire_cancelled_thread(worker, _STOP_WAIT_MS)


class NetworkConnectionForm(QWidget):
    """Shared form for editing network connection details and credentials."""

    changed = Signal()  # Emitted whenever any field changes

    def __init__(self, parent: Optional[QWidget] = None, show_title: bool = False) -> None:
        super().__init__(parent)
        self.oauth_worker: Optional[CloudOAuthWorker] = None
        self._suppress_changed: bool = False
        self._oauth_workers_holder: list[CloudOAuthWorker] = []
        self.destroyed.connect(
            lambda _obj=None, holder=self._oauth_workers_holder: _retire_oauth_holder(holder)
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("none"))
        layout.setSpacing(space("md"))

        self._header_bar: Optional[DialogHeaderBar] = None
        if show_title:
            self._header_bar = DialogHeaderBar(
                icon_kind="sftp",
                icon_is_protocol=True,
                title=tr("Connection Details"),
                parent=self,
            )
            self._title_label = self._header_bar.title_label
            layout.addWidget(self._header_bar)

        self.form_layout = QFormLayout()
        from .typography import configure_form
        configure_form(self.form_layout)

        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText(tr("My Server (optional)"))

        self.scheme_combo = QComboBox()
        self.scheme_combo.addItems(available_schemes())
        self.scheme_combo.currentTextChanged.connect(self._on_scheme_changed)


        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText(tr("hostname or IP"))

        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText(tr("Default"))
        self.port_edit.setValidator(QIntValidator(1, 65535, self))

        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText(tr("username"))
        self.user_edit.textChanged.connect(self._on_user_changed)

        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pass_edit.setPlaceholderText(tr("password (not stored unless 'Remember' is checked)"))

        key_box = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText(tr("Path to private key (~/.ssh/id_rsa, optional)"))
        self.key_btn = QPushButton(tr("Browse..."))
        self.key_btn.clicked.connect(self._browse_private_key)
        key_box.addWidget(self.key_edit)
        key_box.addWidget(self.key_btn)
        self.key_row_label = QLabel(tr("Private Key:"))

        self.path_edit = QLineEdit()
        self.path_edit.setText("/")

        self.remember_cb = QCheckBox(tr("Remember password (stored in system keychain)"))

        self.client_id_edit = QLineEdit()
        self.client_id_row_label = QLabel(tr("Client ID:"))
        self.client_secret_edit = QLineEdit()
        self.client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.client_secret_row_label = QLabel(tr("Client Secret:"))
        self.oauth_help_label = QLabel()
        self.oauth_help_label.setOpenExternalLinks(True)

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

        self.label_row_label = QLabel(tr("Label:"))
        self.scheme_row_label = QLabel(tr("Protocol:"))
        self.host_row_label = QLabel(tr("Host:"))
        self.port_row_label = QLabel(tr("Port:"))
        self.user_row_label = QLabel(tr("Username:"))
        self.pass_row_label = QLabel(tr("Password:"))
        self.path_row_label = QLabel(tr("Remote Path:"))

        self.form_layout.addRow(self.label_row_label, self.label_edit)
        self.form_layout.addRow(self.scheme_row_label, self.scheme_combo)
        self.form_layout.addRow(self.host_row_label, self.host_edit)
        self.form_layout.addRow(self.port_row_label, self.port_edit)
        self.form_layout.addRow(self.user_row_label, self.user_edit)
        self.form_layout.addRow(self.pass_row_label, self.pass_edit)
        self.form_layout.addRow(self.key_row_label, key_box)
        self.form_layout.addRow(self.path_row_label, self.path_edit)
        self.form_layout.addRow("", self.remember_cb)
        self.form_layout.addRow(self.client_id_row_label, self.client_id_edit)
        self.form_layout.addRow(self.client_secret_row_label, self.client_secret_edit)
        self.form_layout.addRow("", self.oauth_help_label)
        self.form_layout.addRow(self.oauth_row_label, self.oauth_box)

        # Primary connection fields live on a rounded card.
        self.form_card = DialogCardFrame(self)
        card_layout = QVBoxLayout(self.form_card)
        card_layout.setContentsMargins(*insets("lg"))
        card_layout.setSpacing(space("md"))
        card_layout.addLayout(self.form_layout)
        layout.addWidget(self.form_card)

        # Advanced Settings section
        self.advanced_group = QGroupBox(tr("Advanced Settings"))
        adv_form = QFormLayout(self.advanced_group)
        configure_form(adv_form)

        self.verify_ssl_cb = QCheckBox(tr("Verify SSL certificate"))
        self.verify_ssl_cb.setChecked(True)
        self.verify_ssl_cb.setToolTip(tr("Validate server SSL/TLS certificates against trusted authorities"))
        self.verify_ssl_row_label = QLabel(tr("SSL/TLS:"))

        self.passive_cb = QCheckBox(tr("Passive mode (PASV)"))
        self.passive_cb.setChecked(True)
        self.passive_cb.setToolTip(tr("Use passive transfer mode (PASV), recommended for NAT and firewalls"))
        self.passive_row_label = QLabel(tr("Data Mode:"))

        self.encoding_combo = QComboBox()
        self.encoding_combo.addItems(["utf-8", "gbk", "gb18030", "big5", "shift_jis", "euc-kr", "latin-1"])
        self.encoding_combo.setToolTip(tr("Character encoding used for filenames on the remote server"))
        self.encoding_row_label = QLabel(tr("Encoding:"))

        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(1, 3600)
        self.timeout_spin.setValue(15)
        self.timeout_spin.setSuffix(tr(" s"))
        self.timeout_spin.setToolTip(tr("Network socket timeout in seconds"))
        self.timeout_row_label = QLabel(tr("Timeout:"))

        adv_form.addRow(self.verify_ssl_row_label, self.verify_ssl_cb)
        adv_form.addRow(self.passive_row_label, self.passive_cb)
        adv_form.addRow(self.encoding_row_label, self.encoding_combo)
        adv_form.addRow(self.timeout_row_label, self.timeout_spin)

        layout.addWidget(self.advanced_group)
        # Keep the title and rows top-aligned; surplus height (e.g. short cloud
        # forms) goes below the form instead of stretching the title (#256).
        layout.addStretch(1)

        # Connect signals for live change tracking
        for w in (self.label_edit, self.host_edit, self.port_edit,
                  self.user_edit, self.pass_edit, self.key_edit, self.path_edit,
                  self.client_id_edit, self.client_secret_edit):
            w.textChanged.connect(self._emit_changed)
        self.scheme_combo.currentIndexChanged.connect(self._emit_changed)
        self.remember_cb.stateChanged.connect(self._emit_changed)
        self.verify_ssl_cb.stateChanged.connect(self._emit_changed)
        self.passive_cb.stateChanged.connect(self._emit_changed)
        self.encoding_combo.currentIndexChanged.connect(self._emit_changed)
        self.timeout_spin.valueChanged.connect(self._emit_changed)

        self._on_scheme_changed(self.scheme_combo.currentText(), emit_changed=False)

    def _emit_changed(self, *_args) -> None:
        if not self._suppress_changed:
            self.changed.emit()

    def _retire_oauth_worker(self) -> None:
        worker = self.oauth_worker
        self.oauth_worker = None
        if worker is not None and worker in self._oauth_workers_holder:
            self._oauth_workers_holder.remove(worker)
        if worker is not None and shiboken6.isValid(worker):
            _disconnect_signal_quietly(worker.finished_auth, self._on_oauth_finished)
            if hasattr(worker, "cancel"):
                worker.cancel()
            else:
                worker.requestInterruption()
            retire_cancelled_thread(worker, _STOP_WAIT_MS)
        _retire_oauth_holder(self._oauth_workers_holder)

    def retranslate_ui(self) -> None:
        """Update all UI text when the application language changes."""
        prev_suppress = self._suppress_changed
        self._suppress_changed = True
        try:
            if hasattr(self, "_title_label"):
                self._title_label.setText(tr("Connection Details"))
            self.label_edit.setPlaceholderText(tr("My Server (optional)"))
            self.host_edit.setPlaceholderText(tr("hostname or IP"))
            self.port_edit.setPlaceholderText(tr("Default"))
            self.pass_edit.setPlaceholderText(tr("password (not stored unless 'Remember' is checked)"))
            self.key_edit.setPlaceholderText(tr("Path to private key (~/.ssh/id_rsa, optional)"))
            self.key_btn.setText(tr("Browse..."))
            self.key_row_label.setText(tr("Private Key:"))
            self.remember_cb.setText(tr("Remember password (stored in system keychain)"))
            self.label_row_label.setText(tr("Label:"))
            self.scheme_row_label.setText(tr("Protocol:"))
            self.host_row_label.setText(tr("Host:"))
            self.port_row_label.setText(tr("Port:"))
            self.pass_row_label.setText(tr("Password:"))
            self.path_row_label.setText(tr("Remote Path:"))
            self.oauth_row_label.setText(tr("OAuth:"))

            # Advanced Settings
            self.advanced_group.setTitle(tr("Advanced Settings"))
            self.verify_ssl_cb.setText(tr("Verify SSL certificate"))
            self.verify_ssl_cb.setToolTip(tr("Validate server SSL/TLS certificates against trusted authorities"))
            self.verify_ssl_row_label.setText(tr("SSL/TLS:"))

            self.passive_cb.setText(tr("Passive mode (PASV)"))
            self.passive_cb.setToolTip(tr("Use passive transfer mode (PASV), recommended for NAT and firewalls"))
            self.passive_row_label.setText(tr("Data Mode:"))

            self.encoding_combo.setToolTip(tr("Character encoding used for filenames on the remote server"))
            self.encoding_row_label.setText(tr("Encoding:"))

            self.timeout_spin.setSuffix(tr(" s"))
            self.timeout_spin.setToolTip(tr("Network socket timeout in seconds"))
            self.timeout_row_label.setText(tr("Timeout:"))

            self._on_scheme_changed(self.scheme_combo.currentText(), emit_changed=False)
        finally:
            self._suppress_changed = prev_suppress

    def _browse_private_key(self) -> None:
        import os
        from PySide6.QtWidgets import QFileDialog
        from atbcmder.utils.path_utils import real_home
        ssh_dir = os.path.join(real_home(), ".ssh")
        start_dir = ssh_dir if os.path.exists(ssh_dir) else real_home()
        path, _ = QFileDialog.getOpenFileName(self, tr("Select SSH Private Key"), start_dir)
        if path:
            self.key_edit.setText(path)

    def _on_scheme_changed(self, scheme: str, *, emit_changed: bool = True) -> None:
        if getattr(self, "_header_bar", None) is not None:
            self._header_bar.set_icon_kind(scheme)
        is_cloud = (scheme in ("gdrive", "dropbox"))
        is_sftp = (scheme == "sftp")
        is_ftp = (scheme in ("ftp", "ftps"))
        is_ssl = (scheme in ("ftps", "webdavs"))

        default_port = _SCHEME_DEFAULTS.get(scheme, 0)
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
        # The key row's field is a layout; hide the whole row so it leaves no gap (#256).
        self.form_layout.setRowVisible(self.key_row_label, is_sftp)

        self.oauth_box.setVisible(is_cloud)
        self.oauth_btn.setVisible(is_cloud)
        self.oauth_row_label.setVisible(is_cloud)
        self.client_id_edit.setVisible(is_cloud)
        self.client_id_row_label.setVisible(is_cloud)
        self.client_secret_edit.setVisible(is_cloud)
        self.client_secret_row_label.setVisible(is_cloud)
        self.oauth_help_label.setVisible(is_cloud)

        # Advanced Settings visibility and scheme-dependent state
        self.advanced_group.setVisible(not is_cloud)
        self.verify_ssl_cb.setEnabled(is_ssl)
        self.verify_ssl_row_label.setEnabled(is_ssl)
        self.passive_cb.setEnabled(is_ftp)
        self.passive_row_label.setEnabled(is_ftp)
        self.encoding_combo.setEnabled(is_ftp)
        self.encoding_row_label.setEnabled(is_ftp)
        self.timeout_spin.setEnabled(not is_cloud)
        self.timeout_row_label.setEnabled(not is_cloud)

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
                tip = _strip_markdown_links(tr(
                    "Open [Google Cloud Console Credentials](https://console.cloud.google.com/apis/credentials);\n"
                    "Ensure Google Drive API is enabled in your project;\n"
                    "Click Create Credentials -> OAuth client ID;\n"
                    "Select Desktop app as Application type;\n"
                    "Copy the generated Client ID and Client Secret.\n\n"
                    "Note: In the browser authorization step, Google will show a security warning. This is normal. Expand options and click 'Continue anyway' to proceed."
                ))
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
                tip = _strip_markdown_links(tr(
                    "Open [Dropbox App Console](https://www.dropbox.com/developers/apps);\n"
                    "Create an app with Scoped access and Full Dropbox access;\n"
                    "In the Permissions tab, check: files.metadata.read, files.content.read, files.content.write, account_info.read (then click Submit at the bottom);\n"
                    "In the Settings tab, add redirect URI: http://127.0.0.1:53682/callback;\n"
                    "Copy the generated App Key and App Secret."
                ))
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

        if emit_changed and not self._suppress_changed:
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
            self.oauth_status_label.setText(safe_tr("✓ Authorized (%s)", user))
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

        # If a previous OAuth flow is still running, retire it safely before starting a new one.
        self._retire_oauth_worker()

        self.oauth_btn.setEnabled(False)
        self.oauth_btn.setText(tr("Waiting for browser authorization..."))
        if scheme == "gdrive":
            self.oauth_status_label.setText(tr("Browser opened. If a security warning appears, expand options and click 'Continue anyway'."))
        elif scheme == "dropbox":
            self.oauth_status_label.setText(tr("Browser opened. Please grant access in your browser to authorize ATBCmder."))
        worker = CloudOAuthWorker(scheme, custom_client_id=cid, custom_client_secret=sec)
        self.oauth_worker = worker
        self._oauth_workers_holder.append(worker)
        worker.finished_auth.connect(self._on_oauth_finished)
        worker.finished.connect(lambda w=worker: delete_thread_when_finished(w))
        worker.start()

    def _on_oauth_finished(self, success: bool, account: str, error: str) -> None:
        if not shiboken6.isValid(self):
            return
        worker = self.oauth_worker
        if worker is not None and worker in self._oauth_workers_holder:
            self._oauth_workers_holder.remove(worker)
        self.oauth_worker = None
        self.oauth_btn.setEnabled(True)
        scheme = self.scheme_combo.currentText()
        if success:
            self.user_edit.setText(account)
            self._update_oauth_status(scheme)
            try:
                from atbcmder.vfs.session_cache import VFSSessionCache
                VFSSessionCache.disconnect(f"vfs://{scheme}://{account}/")
            except Exception as exc:  # No cached session to drop; the next connect uses the new token.
                logger.debug("Failed to clear VFS session cache after OAuth grant: %s", exc)
            self.changed.emit()
            notify_in_window(self, safe_tr("Successfully authorized account: %s", account))
        else:
            self._update_oauth_status(scheme)
            QMessageBox.critical(self, tr("Authorization Failed"), error or tr("Authorization was cancelled or timed out."))

    def load(self, conn: ConnectionConfig) -> None:
        prev_suppress = self._suppress_changed
        self._suppress_changed = True
        try:
            self.label_edit.setText(conn.label)
            idx = self.scheme_combo.findText(conn.scheme)
            if idx >= 0:
                self.scheme_combo.setCurrentIndex(idx)
            else:
                self.scheme_combo.setCurrentText(conn.scheme)
            self.host_edit.setText(conn.host)
            self.port_edit.setText(str(conn.port) if conn.port else "")
            self.user_edit.setText(conn.user)
            self.pass_edit.setText(conn.password or "")
            self.key_edit.setText(getattr(conn, "private_key", "") or "")
            self.client_id_edit.setText(getattr(conn, "custom_client_id", "") or "")
            self.client_secret_edit.setText(getattr(conn, "custom_client_secret", "") or "")
            self.path_edit.setText(conn.remote_path or "/")
            self.remember_cb.setChecked(conn.save_password)

            # Advanced settings
            self.verify_ssl_cb.setChecked(getattr(conn, "verify_ssl", True))
            self.passive_cb.setChecked(getattr(conn, "passive_mode", True))
            encoding = getattr(conn, "encoding", "utf-8") or "utf-8"
            enc_idx = self.encoding_combo.findText(encoding, Qt.MatchFixedString)
            if enc_idx >= 0:
                self.encoding_combo.setCurrentIndex(enc_idx)
            else:
                self.encoding_combo.setCurrentText(encoding)
            self.timeout_spin.setValue(int(getattr(conn, "timeout", 15) or 15))

            self._on_scheme_changed(conn.scheme, emit_changed=False)
            self.setEnabled(True)
        finally:
            self._suppress_changed = prev_suppress

    def clear(self) -> None:
        prev_suppress = self._suppress_changed
        self._suppress_changed = True
        try:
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
            self.verify_ssl_cb.setChecked(True)
            self.passive_cb.setChecked(True)
            self.encoding_combo.setCurrentText("utf-8")
            self.timeout_spin.setValue(15)
            self._on_scheme_changed(self.scheme_combo.currentText(), emit_changed=False)
            self.setEnabled(True)
        finally:
            self._suppress_changed = prev_suppress

    def build(self) -> ConnectionConfig:
        port = 0
        if self.port_edit.text().strip().isdecimal():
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
            private_key=expand_user(self.key_edit.text().strip()),
            custom_client_id=self.client_id_edit.text().strip(),
            custom_client_secret=self.client_secret_edit.text().strip(),
            verify_ssl=self.verify_ssl_cb.isChecked(),
            passive_mode=self.passive_cb.isChecked(),
            encoding=self.encoding_combo.currentText().strip() or "utf-8",
            timeout=self.timeout_spin.value(),
        )


class NetworkConnectionDialog(QDialog):
    def __init__(self, parent=None, conn: ConnectionConfig = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Connect to Network Server"))
        self.conn_manager = ConnectionManager()
        self.result_url = ""
        self.test_worker: Optional[ConnectionTestWorker] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            icon_kind="sftp",
            icon_is_protocol=True,
            title=tr("Connect to Network Server"),
            parent=self,
        )
        layout.addWidget(self._header_bar)

        self.form = NetworkConnectionForm(self)
        layout.addWidget(self.form)
        self._header_bar.set_icon_kind(self.form.scheme_combo.currentText())
        self.form.scheme_combo.currentTextChanged.connect(self._header_bar.set_icon_kind)

        # Expose widgets directly on self for full backward compatibility
        self.label_edit = self.form.label_edit
        self.label_row_label = self.form.label_row_label
        self.scheme_combo = self.form.scheme_combo
        self.scheme_row_label = self.form.scheme_row_label
        self.host_edit = self.form.host_edit
        self.host_row_label = self.form.host_row_label
        self.port_edit = self.form.port_edit
        self.port_row_label = self.form.port_row_label
        self.user_edit = self.form.user_edit
        self.user_row_label = self.form.user_row_label
        self.pass_edit = self.form.pass_edit
        self.pass_row_label = self.form.pass_row_label
        self.key_edit = self.form.key_edit
        self.key_btn = self.form.key_btn
        self.key_row_label = self.form.key_row_label
        self.path_edit = self.form.path_edit
        self.path_row_label = self.form.path_row_label
        self.remember_cb = self.form.remember_cb
        self.client_id_edit = self.form.client_id_edit
        self.client_id_row_label = self.form.client_id_row_label
        self.client_secret_edit = self.form.client_secret_edit
        self.client_secret_row_label = self.form.client_secret_row_label
        self.oauth_help_label = self.form.oauth_help_label
        self.oauth_box = self.form.oauth_box
        self.oauth_status_label = self.form.oauth_status_label
        self.oauth_btn = self.form.oauth_btn
        self.oauth_row_label = self.form.oauth_row_label

        # Advanced Settings fields
        self.advanced_group = self.form.advanced_group
        self.verify_ssl_cb = self.form.verify_ssl_cb
        self.passive_cb = self.form.passive_cb
        self.encoding_combo = self.form.encoding_combo
        self.timeout_spin = self.form.timeout_spin

        self.test_btn = QPushButton(tr("Test Connection"))
        self.test_btn.clicked.connect(self.test_connection)
        
        self.save_btn = QPushButton(tr("Save Connection"))
        self.save_btn.clicked.connect(self.do_save_connection)

        self.connect_btn = QPushButton(tr("Connect"))
        self.connect_btn.clicked.connect(self.do_connect)
        self.connect_btn.setDefault(True)
        
        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.clicked.connect(self.reject)

        layout.addWidget(make_hairline_divider(self))

        # Platform order via roles (macOS: [Test][Save] ... [Cancel][Connect]).
        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.test_btn, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self.save_btn, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self.cancel_btn, QDialogButtonBox.ButtonRole.RejectRole)
        self.button_box.addButton(self.connect_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(self.button_box)

        if conn:
            self.load_conn(conn)

    def retranslate_ui(self) -> None:
        """Update window and action button titles when language changes."""
        self.setWindowTitle(tr("Connect to Network Server"))
        self._header_bar.set_title(tr("Connect to Network Server"))
        self.form.retranslate_ui()
        self.test_btn.setText(tr("Test Connection"))
        self.save_btn.setText(tr("Save Connection"))
        self.connect_btn.setText(tr("Connect"))
        self.cancel_btn.setText(tr("Cancel"))

    @property
    def oauth_worker(self) -> Optional[CloudOAuthWorker]:
        return self.form.oauth_worker

    @oauth_worker.setter
    def oauth_worker(self, worker: Optional[CloudOAuthWorker]) -> None:
        self.form.oauth_worker = worker

    def _on_scheme_changed(self, scheme: str, *, emit_changed: bool = True) -> None:
        self.form._on_scheme_changed(scheme, emit_changed=emit_changed)

    def _on_user_changed(self, text: str) -> None:
        self.form._on_user_changed(text)

    def _update_oauth_status(self, scheme: str) -> None:
        self.form._update_oauth_status(scheme)

    def _start_oauth_flow(self) -> None:
        self.form._start_oauth_flow()

    def _on_oauth_finished(self, success: bool, account: str, error: str) -> None:
        self.form._on_oauth_finished(success, account, error)

    def _browse_private_key(self) -> None:
        self.form._browse_private_key()

    def load_conn(self, conn: ConnectionConfig) -> None:
        try:
            from atbcmder.vfs.connection_manager import ConnectionManager
            cm = ConnectionManager()
            actual_password = cm.get_password(conn.label) or conn.password
            cid, sec = cm.get_client_credentials(conn.label)
        except Exception:
            actual_password = conn.password
            cid, sec = "", ""

        prev_suppress = self.form._suppress_changed
        self.form._suppress_changed = True
        try:
            self.form.load(conn)
            if actual_password:
                self.form.pass_edit.setText(actual_password)
            if cid:
                self.form.client_id_edit.setText(cid)
            if sec:
                self.form.client_secret_edit.setText(sec)
        finally:
            self.form._suppress_changed = prev_suppress
        self._header_bar.set_icon_kind(self.form.scheme_combo.currentText())

    def build_config(self) -> ConnectionConfig:
        return self.form.build()

    def _validate_config(self, cfg: ConnectionConfig) -> bool:
        if cfg.scheme in ("gdrive", "dropbox"):
            if not cfg.user:
                QMessageBox.warning(self, tr("Account Required"), tr("Please log in with browser to authorize your account before connecting."))
                return False
            auth = CloudAuthManager()
            if not auth.load_tokens(cfg.scheme, cfg.user):
                QMessageBox.warning(self, tr("Not Authorized"), safe_tr("No authorization token found for %s. Please click 'Log in with Browser...'.", cfg.user))
                return False
            return True

        if not cfg.host:
            QMessageBox.warning(self, tr("Error"), tr("Host is required."))
            return False
        port_text = self.form.port_edit.text().strip()
        if port_text and (not port_text.isdecimal() or not (1 <= int(port_text) <= 65535)):
            QMessageBox.warning(self, tr("Error"), f"{tr('Port:')} 1-65535")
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

    def _retire_test_worker(self) -> None:
        worker = getattr(self, "test_worker", None)
        self.test_worker = None
        if worker is not None and shiboken6.isValid(worker):
            _disconnect_signal_quietly(worker.finished_test, self._on_test_finished)
            if hasattr(worker, "cancel"):
                worker.cancel()
            else:
                worker.requestInterruption()
            retire_cancelled_thread(worker, _STOP_WAIT_MS)

    def _retire_workers(self) -> None:
        if hasattr(self, "form") and shiboken6.isValid(self.form):
            self.form._retire_oauth_worker()
        self._retire_test_worker()

    def test_connection(self):
        cfg = self.build_config()
        if not self._validate_config(cfg):
            return

        self._retire_test_worker()
        self.test_btn.setEnabled(False)
        self.test_btn.setText(tr("Testing..."))

        worker = ConnectionTestWorker(
            cfg.uri,
            cfg.password,
            private_key=cfg.private_key,
            custom_client_id=cfg.custom_client_id,
            custom_client_secret=cfg.custom_client_secret,
            verify_ssl=cfg.verify_ssl,
            passive_mode=cfg.passive_mode,
            encoding=cfg.encoding,
            timeout=cfg.timeout,
            parent_widget=self,
        )
        self.test_worker = worker
        worker.finished_test.connect(self._on_test_finished)
        worker.finished.connect(lambda w=worker: delete_thread_when_finished(w))
        worker.start()

    def _on_test_finished(self, success: bool, message: str):
        if not shiboken6.isValid(self):
            return
        self.test_worker = None
        self.test_btn.setEnabled(True)
        self.test_btn.setText(tr("Test Connection"))
        if success:
            notify_in_window(self, message)
        else:
            QMessageBox.critical(self, tr("Test"), safe_tr("Connection failed: %s", message))

    def do_save_connection(self):
        cfg = self.build_config()
        if not self._validate_config(cfg):
            return

        from ..vfs.session_cache import VFSSessionCache
        existing = self.conn_manager.get_connection(cfg.label)
        options_before = VFSSessionCache.live_options(cfg.uri)
        cred_error: Optional[CredentialStoreError] = None
        try:
            if existing:
                ans = QMessageBox.question(
                    self,
                    tr("Overwrite"),
                    safe_tr("'%s' already exists. Overwrite it?", cfg.label),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
                self.conn_manager.update_connection(cfg.label, cfg)
            else:
                self.conn_manager.add_connection(cfg)
        except CredentialStoreError as e:
            cred_error = e  # all but the password was saved
        use_saved_credentials(cfg, existing)
        use_saved_options(cfg, options_before)
        if cred_error is not None:
            QMessageBox.warning(self, tr("Keychain Error"), str(cred_error))
        else:
            notify_in_window(self, safe_tr("Connection '%s' saved.", cfg.label))

    def do_connect(self):
        cfg = self.build_config()
        if not self._validate_config(cfg):
            return
            
        self.result_url = cfg.uri
        from ..vfs.session_cache import VFSSessionCache
        if cfg.password:
            VFSSessionCache.register_temp_password(cfg.uri, cfg.password)
            if cfg.save_password and cfg.scheme not in ("gdrive", "dropbox"):
                self._remember_password(cfg)
        if cfg.private_key:
            VFSSessionCache.register_temp_private_key(cfg.uri, cfg.private_key)
        if cfg.custom_client_id:
            VFSSessionCache.register_temp_client_credentials(cfg.uri, cfg.custom_client_id, cfg.custom_client_secret)
        VFSSessionCache.register_temp_options(
            cfg.uri,
            timeout=cfg.timeout,
            passive_mode=cfg.passive_mode,
            encoding=cfg.encoding,
            verify_ssl=cfg.verify_ssl,
        )

        super().accept()

    def _remember_password(self, cfg: ConnectionConfig) -> None:
        """Keep the promise of the ticked "Remember password" box, which needs a saved connection.

        The advanced settings are left out: a box about the password must not make skipping
        certificate checks permanent. "Save Connection" stores them.
        """
        from .network_credentials_helper import find_saved_connection, remember_network_password
        conn = ConnectionConfig(
            label=cfg.label,
            scheme=cfg.scheme,
            host=cfg.host,
            port=cfg.port,
            user=cfg.user,
            password=cfg.password,
            remote_path=cfg.remote_path,
            private_key=cfg.private_key,
        )
        saved = find_saved_connection(self.conn_manager, cfg.scheme, cfg.host, cfg.user, cfg.port)
        remember_network_password(self, self.conn_manager, conn, saved)

    def reject(self) -> None:
        self._retire_workers()
        super().reject()

    def done(self, result: int) -> None:
        self._retire_workers()
        super().done(result)

    def closeEvent(self, event) -> None:
        """Stop the OAuth and Test worker threads on dialog close."""
        self._retire_workers()
        super().closeEvent(event)
