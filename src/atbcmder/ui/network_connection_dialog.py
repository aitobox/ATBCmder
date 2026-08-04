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

class ConnectionTestWorker(QThread):
    finished_test = Signal(bool, str)
    
    def __init__(self, uri: str, password: str):
        super().__init__()
        self.uri = uri
        self.password = password
        
    def run(self):
        url_obj = parse_vfs_url(self.uri)
        if not url_obj:
            self.finished_test.emit(False, tr("Invalid URI"))
            return
            
        if self.password:
            url_obj.password = self.password
            
        driver = create_driver(url_obj)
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
from ..core.i18n import tr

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
        self.scheme_combo.addItems(["ftp", "ftps", "sftp", "smb", "webdav", "webdavs", "gdrive"])

        self.host_edit = QLineEdit()
        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText(tr("Default"))
        
        self.user_edit = QLineEdit()
        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        
        self.path_edit = QLineEdit()
        self.path_edit.setText("/")
        
        self.remember_cb = QCheckBox(tr("Remember password"))

        form.addRow(tr("Label:"), self.label_edit)
        form.addRow(tr("Protocol:"), self.scheme_combo)
        form.addRow(tr("Host:"), self.host_edit)
        form.addRow(tr("Port:"), self.port_edit)
        form.addRow(tr("Username:"), self.user_edit)
        form.addRow(tr("Password:"), self.pass_edit)
        form.addRow(tr("Remote Path:"), self.path_edit)
        form.addRow("", self.remember_cb)

        layout.addLayout(form)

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

    def load_conn(self, conn: ConnectionConfig):
        self.label_edit.setText(conn.label)
        self.scheme_combo.setCurrentText(conn.scheme)
        self.host_edit.setText(conn.host)
        if conn.port:
            self.port_edit.setText(str(conn.port))
        self.user_edit.setText(conn.user)
        self.pass_edit.setText(conn.password)
        self.path_edit.setText(conn.remote_path)
        self.remember_cb.setChecked(conn.save_password)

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
            save_password=self.remember_cb.isChecked()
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
        
        self.test_worker = ConnectionTestWorker(cfg.uri, cfg.password)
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
        if not cfg.save_password and cfg.password:
            from ..vfs.session_cache import VFSSessionCache
            VFSSessionCache.register_temp_password(cfg.uri, cfg.password)
            
        super().accept()
