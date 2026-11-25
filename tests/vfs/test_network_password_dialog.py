# tests/test_network_password_dialog.py
import pytest
from PySide6.QtWidgets import QApplication, QLineEdit, QCheckBox
from atbcmder.ui.network_password_dialog import NetworkPasswordDialog

@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])

def test_network_password_dialog_initial_state(qapp):
    dlg = NetworkPasswordDialog(
        label="NAS",
        scheme="sftp",
        host="192.168.1.50",
        user="admin",
        port=22,
    )
    assert dlg.user_edit.text() == "admin"
    assert dlg.pass_edit.text() == ""
    assert dlg.pass_edit.echoMode() == QLineEdit.EchoMode.Password
    assert not dlg.remember_cb.isChecked()
    assert not dlg.btn_connect.isEnabled()  # Disabled when password is empty

def test_network_password_dialog_input_and_accept(qapp):
    dlg = NetworkPasswordDialog(label="FTP Site", scheme="ftp", host="ftp.test.com", user="test")
    dlg.pass_edit.setText("mysecret")
    dlg.remember_cb.setChecked(True)
    assert dlg.btn_connect.isEnabled()
    assert dlg.password() == "mysecret"
    assert dlg.save_password() is True

def test_network_password_dialog_toggle_echo_mode(qapp):
    dlg = NetworkPasswordDialog(label="WebDAV", scheme="webdav", host="webdav.local", user="webuser")
    assert dlg.pass_edit.echoMode() == QLineEdit.EchoMode.Password
    dlg.btn_toggle_echo.click()
    assert dlg.pass_edit.echoMode() == QLineEdit.EchoMode.Normal
    dlg.btn_toggle_echo.click()
    assert dlg.pass_edit.echoMode() == QLineEdit.EchoMode.Password
