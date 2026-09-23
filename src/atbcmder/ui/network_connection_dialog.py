"""
Dialog to input network connection details.
"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QComboBox, QCheckBox, QPushButton, QMessageBox, QDialogButtonBox
)
from PySide6.QtCore import Qt, QThread, Signal

from ..vfs.registry import create_driver
from ..vfs.base_network import parse_vfs_url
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

    def __init__(self, uri: str, password: str, private_key: str = "", parent_widget=None):
        super().__init__()
        self.uri = uri
        self.password = password
        self.private_key = private_key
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


class NetworkConnectionDialog(QDialog):
    def __init__(self, parent=None, conn: ConnectionConfig = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Connect to Network Server"))
        self.conn_manager = ConnectionManager()
        self.result_url = ""
        self.save_connection = False

        layout = QVBoxLayout(self)

        form = QFormLayout()

        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText(tr("My Server (optional)"))

        self.scheme_combo = QComboBox()
        self.scheme_combo.addItems(["ftp", "ftps", "sftp", "smb", "webdav", "webdavs"])
        self.scheme_combo.currentTextChanged.connect(self._on_scheme_changed)

        self.host_edit = QLineEdit()
        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText(tr("Default"))
        
        self.user_edit = QLineEdit()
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
        
        self.path_edit = QLineEdit()
        self.path_edit.setText("/")
        
        self.remember_cb = QCheckBox(tr("Remember password"))

        form.addRow(tr("Label:"), self.label_edit)
        form.addRow(tr("Protocol:"), self.scheme_combo)
        form.addRow(tr("Host:"), self.host_edit)
        form.addRow(tr("Port:"), self.port_edit)
        form.addRow(tr("Username:"), self.user_edit)
        form.addRow(tr("Password:"), self.pass_edit)
        form.addRow(self.key_row_label, key_box)
        form.addRow(tr("Remote Path:"), self.path_edit)
        form.addRow("", self.remember_cb)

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
        is_sftp = (scheme == "sftp")
        self.key_edit.setEnabled(is_sftp)
        self.key_btn.setEnabled(is_sftp)
        self.key_row_label.setEnabled(is_sftp)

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
        self.pass_edit.setText(conn.password)
        self.key_edit.setText(getattr(conn, "private_key", "") or "")
        self.path_edit.setText(conn.remote_path)
        self.remember_cb.setChecked(conn.save_password)
        self._on_scheme_changed(conn.scheme)

    def build_config(self) -> ConnectionConfig:
        port = 0
        if self.port_edit.text().strip().isdigit():
            port = int(self.port_edit.text().strip())
            
        label = self.label_edit.text().strip()
        if not label:
            label = f"{self.user_edit.text()}@{self.host_edit.text()}"
            
        return ConnectionConfig(
            label=label,
            scheme=self.scheme_combo.currentText(),
            host=self.host_edit.text().strip(),
            port=port,
            user=self.user_edit.text().strip(),
            password=self.pass_edit.text(),
            remote_path=self.path_edit.text().strip() or "/",
            save_password=self.remember_cb.isChecked(),
            private_key=self.key_edit.text().strip(),
        )

    def _validate_config(self, cfg: ConnectionConfig) -> bool:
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
            
        super().accept()

