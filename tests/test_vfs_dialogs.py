"""
Tests for NetworkConnectionDialog and ConnectionManagerDialog UI logic and fields.
"""

import pytest
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog, ConnectionTestWorker
from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog, _EditPanel, _TestWorker, _SCHEME_DEFAULTS
from atbcmder.vfs.connection_manager import ConnectionConfig


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_network_connection_dialog_gdrive(qapp):
    """'gdrive' and 'dropbox' are now supported in the scheme dropdown."""
    dlg = NetworkConnectionDialog()
    schemes = [dlg.scheme_combo.itemText(i) for i in range(dlg.scheme_combo.count())]
    assert "gdrive" in schemes
    assert "dropbox" in schemes
    assert "sftp" in schemes
    assert "ftp" in schemes
    assert "webdav" in schemes
    assert "webdavs" in schemes


def test_network_connection_dialog_private_key_wiring(qapp):
    """NetworkConnectionDialog should enable key_edit for SFTP, and save/load private_key."""
    dlg = NetworkConnectionDialog()

    # Default scheme is ftp -> key_edit should be disabled
    dlg.scheme_combo.setCurrentText("ftp")
    assert not dlg.key_edit.isEnabled()

    # Switch to sftp -> key_edit should be enabled
    dlg.scheme_combo.setCurrentText("sftp")
    assert dlg.key_edit.isEnabled()
    assert dlg.key_btn.isEnabled()

    # Build config with private key
    dlg.host_edit.setText("test.example.com")
    dlg.user_edit.setText("testuser")
    dlg.key_edit.setText("/Users/test/.ssh/id_rsa")
    cfg = dlg.build_config()

    assert cfg.private_key == "/Users/test/.ssh/id_rsa"
    assert cfg.scheme == "sftp"

    # Load conn with private key
    conn = ConnectionConfig(
        label="MyServer",
        scheme="sftp",
        host="test.example.com",
        user="testuser",
        private_key="/Users/test/.ssh/id_ed25519",
    )
    dlg.load_conn(conn)
    assert dlg.key_edit.text() == "/Users/test/.ssh/id_ed25519"
    assert dlg.key_edit.isEnabled()


def test_connection_manager_dialog_gdrive():
    """'gdrive' and 'dropbox' should be in ConnectionManagerDialog default schemes."""
    assert "gdrive" in _SCHEME_DEFAULTS
    assert "dropbox" in _SCHEME_DEFAULTS


def test_connection_manager_edit_panel_cloud_form_adaptation(qapp):
    """_EditPanel in ConnectionManagerDialog should adapt form dynamically for cloud drives."""
    panel = _EditPanel()
    panel.show()
    panel.setEnabled(True)

    # Initially default or SFTP
    panel.scheme_combo.setCurrentText("sftp")
    assert not panel.host_edit.isHidden()
    assert not panel.pass_edit.isHidden()
    assert not panel.port_edit.isHidden()
    assert not panel.remember_cb.isHidden()
    assert hasattr(panel, "oauth_btn")
    assert panel.oauth_btn.isHidden()
    assert panel.user_row_label.text() in ("Username:", "用户名:")

    # Switch to Google Drive
    panel.scheme_combo.setCurrentText("gdrive")
    assert panel.host_edit.isHidden()
    assert panel.pass_edit.isHidden()
    assert panel.port_edit.isHidden()
    assert panel.remember_cb.isHidden()
    assert not panel.oauth_btn.isHidden()
    assert not panel.client_id_edit.isHidden()
    assert not panel.client_secret_edit.isHidden()
    assert panel.user_row_label.text() in ("Account:", "账号:")

    # Switch to Dropbox
    panel.scheme_combo.setCurrentText("dropbox")
    assert panel.host_edit.isHidden()
    assert not panel.oauth_btn.isHidden()
    assert not panel.client_id_edit.isHidden()

    # Switch back to WebDAV
    panel.scheme_combo.setCurrentText("webdav")
    assert not panel.host_edit.isHidden()
    assert not panel.pass_edit.isHidden()
    assert panel.oauth_btn.isHidden()
    assert panel.client_id_edit.isHidden()
    assert panel.client_secret_edit.isHidden()
    assert panel.user_row_label.text() in ("Username:", "用户名:")


def test_connection_manager_edit_panel_build_cloud_config(qapp):
    """_EditPanel.build() should normalize cloud account email and default label."""
    panel = _EditPanel()
    panel.setEnabled(True)
    panel.scheme_combo.setCurrentText("gdrive")
    panel.user_edit.setText("  TestUser@Gmail.Com  ")
    panel.client_id_edit.setText("my_client_id_999")
    panel.client_secret_edit.setText("my_secret_888")
    cfg = panel.build()

    assert cfg.scheme == "gdrive"
    assert cfg.user == "testuser@gmail.com"
    assert cfg.label == "GDRIVE (testuser@gmail.com)"
    assert cfg.custom_client_id == "my_client_id_999"
    assert cfg.custom_client_secret == "my_secret_888"


def test_connection_manager_edit_panel_private_key(qapp):
    """_EditPanel in ConnectionManagerDialog should support private_key field."""
    panel = _EditPanel()
    panel.setEnabled(True)

    panel.scheme_combo.setCurrentText("sftp")
    assert panel.key_edit.isEnabled()
    assert panel.key_btn.isEnabled()

    panel.scheme_combo.setCurrentText("webdav")
    assert not panel.key_edit.isEnabled()

    # Build
    panel.scheme_combo.setCurrentText("sftp")
    panel.host_edit.setText("sftp.host.org")
    panel.key_edit.setText("/path/to/key")
    cfg = panel.build()
    assert cfg.private_key == "/path/to/key"

    # Load
    conn = ConnectionConfig(
        label="ServerKey",
        scheme="sftp",
        host="sftp.host.org",
        private_key="/loaded/key",
    )
    panel.load(conn)
    assert panel.key_edit.text() == "/loaded/key"


def test_connection_test_worker_passes_private_key():
    """_TestWorker should pass private_key and host_key_callback to create_driver for sftp."""
    captured = {}

    def fake_create_driver(url_obj, **kwargs):
        captured["url_obj"] = url_obj
        captured["kwargs"] = kwargs
        driver = MagicMock()
        driver.connect.return_value = True
        driver.is_connected = True
        return driver

    worker = _TestWorker(
        uri="vfs://sftp://user@host.com:22/path",
        password="",
        private_key="/my/ssh/key",
    )

    with patch("atbcmder.ui.connection_manager_dialog.create_driver", side_effect=fake_create_driver):
        worker.run()

    assert "kwargs" in captured
    assert captured["kwargs"].get("private_key") == "/my/ssh/key"
    assert "host_key_callback" in captured["kwargs"]


def test_connection_manager_cloud_validation(qapp, monkeypatch):
    """ConnectionManagerDialog._validate_config handles cloud schemes properly."""
    dlg = ConnectionManagerDialog()

    # 1. Cloud scheme without user -> should fail validation
    cfg_no_user = ConnectionConfig(label="GDrive", scheme="gdrive", user="")
    assert dlg._validate_config(cfg_no_user) is False

    # 2. Cloud scheme with unauthorized user -> should fail validation
    monkeypatch.setattr("atbcmder.vfs.cloud_auth.CloudAuthManager.load_tokens", lambda self, s, u: None)
    cfg_unauth = ConnectionConfig(label="GDrive", scheme="gdrive", user="unauth@gmail.com")
    assert dlg._validate_config(cfg_unauth) is False

    # 3. Cloud scheme with authorized user -> should pass validation (host is not required)
    monkeypatch.setattr("atbcmder.vfs.cloud_auth.CloudAuthManager.load_tokens", lambda self, s, u: "mock_token")
    cfg_auth = ConnectionConfig(label="GDrive", scheme="gdrive", user="auth@gmail.com", host="")
    assert dlg._validate_config(cfg_auth) is True

    # 4. Standard scheme without host -> should fail validation
    cfg_std_no_host = ConnectionConfig(label="SFTP", scheme="sftp", host="")
    assert dlg._validate_config(cfg_std_no_host) is False


def test_connection_manager_dialog_save_and_connect_cloud(qapp, monkeypatch):
    """ConnectionManagerDialog._on_connect sets connect_uri for cloud connections."""
    monkeypatch.setattr("atbcmder.vfs.cloud_auth.CloudAuthManager.load_tokens", lambda self, s, u: "mock_token")
    dlg = ConnectionManagerDialog()
    dlg._edit.scheme_combo.setCurrentText("gdrive")
    dlg._edit.user_edit.setText("user@gmail.com")
    dlg._edit.path_edit.setText("/Documents")

    dlg._on_connect()
    assert dlg.connect_uri == "vfs://gdrive://user@gmail.com/Documents"


def test_connection_manager_dialog_start_oauth_guards_against_placeholder(qapp, monkeypatch):
    """Clicking Log in with Browser when client_id is placeholder shows warning in ConnectionManagerDialog."""
    from PySide6.QtWidgets import QMessageBox

    warn_called = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warn_called.append((title, text)))
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("ATBCMDER_GDRIVE_CLIENT_ID", raising=False)

    dlg = ConnectionManagerDialog()
    dlg._edit.setEnabled(True)
    dlg._edit.scheme_combo.setCurrentText("gdrive")
    dlg._edit.client_id_edit.clear()

    dlg._edit._start_oauth_flow()
    assert len(warn_called) == 1
    assert "OAuth Credentials Required" in warn_called[0][0]
    assert dlg._edit.oauth_worker is None

