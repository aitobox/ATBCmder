"""
Unit tests for NetworkConnectionDialog cloud storage UI adaptation.
"""

from PySide6.QtWidgets import QApplication
import pytest

from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
from atbcmder.vfs.connection_manager import ConnectionConfig


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_dialog_scheme_combo_contains_cloud_drives(qapp):
    """Verify that scheme_combo contains gdrive and dropbox options."""
    dlg = NetworkConnectionDialog()
    items = [dlg.scheme_combo.itemText(i) for i in range(dlg.scheme_combo.count())]
    assert "gdrive" in items
    assert "dropbox" in items


def test_dialog_form_adaptation_on_cloud_scheme(qapp):
    """Verify that fields dynamically adapt when switching between sftp and gdrive."""
    dlg = NetworkConnectionDialog()

    # Default or SFTP
    dlg.show()
    dlg.scheme_combo.setCurrentText("sftp")
    assert not dlg.host_edit.isHidden()
    assert not dlg.pass_edit.isHidden()

    # Switch to Google Drive
    dlg.scheme_combo.setCurrentText("gdrive")
    assert dlg.host_edit.isHidden()
    assert dlg.pass_edit.isHidden()
    assert hasattr(dlg, "oauth_btn")
    assert not dlg.oauth_btn.isHidden()

    # Switch to Dropbox
    dlg.scheme_combo.setCurrentText("dropbox")
    assert dlg.host_edit.isHidden()
    assert not dlg.oauth_btn.isHidden()

    # Switch back to FTP
    dlg.scheme_combo.setCurrentText("ftp")
    assert not dlg.host_edit.isHidden()
    assert not dlg.pass_edit.isHidden()
    assert dlg.oauth_btn.isHidden()


def test_dialog_load_and_save_cloud_connection(qapp):
    """Verify loading a cloud connection populates fields correctly."""
    conn = ConnectionConfig(
        label="My Cloud",
        scheme="gdrive",
        user="testuser@gmail.com",
        remote_path="/Work",
        custom_client_id="my_client_id_123",
        custom_client_secret="my_secret_456",
    )
    dlg = NetworkConnectionDialog(conn=conn)
    assert dlg.scheme_combo.currentText() == "gdrive"
    assert dlg.user_edit.text() == "testuser@gmail.com"
    assert dlg.path_edit.text() == "/Work"
    assert dlg.client_id_edit.text() == "my_client_id_123"
    assert dlg.client_secret_edit.text() == "my_secret_456"

    # Build config should preserve custom credentials
    built = dlg.build_config()
    assert built.custom_client_id == "my_client_id_123"
    assert built.custom_client_secret == "my_secret_456"


def test_dialog_start_oauth_guards_against_placeholder(qapp, monkeypatch):
    """Clicking Log in with Browser when client_id is placeholder should show warning and not start worker."""
    from unittest.mock import MagicMock
    from PySide6.QtWidgets import QMessageBox

    warn_called = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warn_called.append((title, text)))
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("ATBCMDER_GDRIVE_CLIENT_ID", raising=False)

    dlg = NetworkConnectionDialog()
    dlg.scheme_combo.setCurrentText("gdrive")
    dlg.client_id_edit.clear()

    dlg._start_oauth_flow()
    assert len(warn_called) == 1
    assert "OAuth Credentials Required" in warn_called[0][0]
    assert dlg.oauth_worker is None

