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


def test_connection_manager_dialog_no_gdrive():
    """'gdrive' should not be in ConnectionManagerDialog default schemes."""
    assert "gdrive" not in _SCHEME_DEFAULTS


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
