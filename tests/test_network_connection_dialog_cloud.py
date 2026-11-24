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


def test_dialog_gdrive_tooltip_and_i18n(qapp):
    """Verify Google Drive setup step instructions in tooltip for both en and zh_CN."""
    from atbcmder.core.i18n import set_language
    from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog

    try:
        set_language("en")
        dlg = NetworkConnectionDialog()
        dlg.scheme_combo.setCurrentText("gdrive")

        en_tip = dlg.client_id_edit.toolTip()
        assert "Google Cloud Console Credentials" in en_tip
        assert "https://console.cloud.google.com/apis/credentials" in en_tip
        assert "](" not in en_tip
        assert "OAuth client ID" in en_tip
        assert "Desktop app" in en_tip
        assert dlg.oauth_help_label.toolTip() == en_tip
        assert dlg.client_secret_edit.toolTip() == en_tip
        assert dlg.oauth_btn.toolTip() == en_tip

        # Switch away clears tooltip
        dlg.scheme_combo.setCurrentText("sftp")
        assert dlg.client_id_edit.toolTip() == ""
        assert dlg.oauth_help_label.toolTip() == ""

        # Test zh_CN
        set_language("zh_CN")
        assert dlg.tr("Client ID:") == "客户端ID："
        assert dlg.tr("Client Secret:") == "客户端密钥："

        dlg_zh = NetworkConnectionDialog()
        dlg_zh.scheme_combo.setCurrentText("gdrive")

        zh_tip = dlg_zh.client_id_edit.toolTip()
        assert "打开 Google Cloud Console 凭据管理 (https://console.cloud.google.com/apis/credentials)" in zh_tip
        assert "](" not in zh_tip
        assert "Google Drive API" in zh_tip
        assert "OAuth 客户端 ID" in zh_tip
        assert "桌面应用 (Desktop app)" in zh_tip
        assert "客户端密钥" in zh_tip
        assert dlg_zh.oauth_help_label.toolTip() == zh_tip
        assert dlg_zh.client_secret_edit.toolTip() == zh_tip

        # Test zh_TW
        set_language("zh_TW")
        assert dlg.tr("Client ID:") == "用戶端ID："
        assert dlg.tr("Client Secret:") == "用戶端密鑰："
        dlg_tw = NetworkConnectionDialog()
        dlg_tw.scheme_combo.setCurrentText("gdrive")
        tw_gdrive_tip = dlg_tw.client_id_edit.toolTip()
        assert "開啟 Google Cloud Console 憑證管理 (https://console.cloud.google.com/apis/credentials)" in tw_gdrive_tip
        assert "](" not in tw_gdrive_tip

        # Test ConnectionManagerDialog._EditPanel
        set_language("zh_CN")
        cmd_dlg = ConnectionManagerDialog()
        cmd_dlg._edit.scheme_combo.setCurrentText("gdrive")
        panel_tip = cmd_dlg._edit.client_id_edit.toolTip()
        assert "打开 Google Cloud Console 凭据管理 (https://console.cloud.google.com/apis/credentials)" in panel_tip
        assert "](" not in panel_tip
        assert "桌面应用 (Desktop app)" in panel_tip
        assert cmd_dlg._edit.oauth_help_label.toolTip() == panel_tip
    finally:
        set_language("en")


def test_network_connection_dialog_oauth_row_ordered_as_last_control(qapp):
    from PySide6.QtWidgets import QFormLayout
    dlg = NetworkConnectionDialog()
    dlg.scheme_combo.setCurrentText("gdrive")
    form = dlg.findChild(QFormLayout)
    assert form is not None

    user_row = form.getWidgetPosition(dlg.user_edit)[0]
    path_row = form.getWidgetPosition(dlg.path_edit)[0]
    cid_row = form.getWidgetPosition(dlg.client_id_edit)[0]
    csec_row = form.getWidgetPosition(dlg.client_secret_edit)[0]
    help_row = form.getWidgetPosition(dlg.oauth_help_label)[0]
    oauth_row = form.getWidgetPosition(dlg.oauth_box)[0]

    assert user_row < path_row
    assert path_row < cid_row
    assert cid_row < csec_row
    assert csec_row < help_row
    assert help_row < oauth_row
    assert oauth_row == form.rowCount() - 1


def test_dialog_dropbox_tooltip(qapp):
    """Verify Dropbox setup step instructions in tooltip and fixed port for OAuth loopback."""
    from atbcmder.core.i18n import set_language
    from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog

    try:
        dlg = NetworkConnectionDialog()
        dlg.scheme_combo.setCurrentText("dropbox")

        tip = dlg.client_id_edit.toolTip()
        assert "Dropbox App Console (https://www.dropbox.com/developers/apps)" in tip
        assert "](" not in tip
        assert "files.metadata.read" in tip
        assert "53682" in tip
        assert dlg.oauth_help_label.toolTip() == tip
        assert dlg.client_secret_edit.toolTip() == tip
        assert dlg.oauth_btn.toolTip() == tip

        cmd_dlg = ConnectionManagerDialog()
        cmd_dlg._edit.scheme_combo.setCurrentText("dropbox")
        panel_tip = cmd_dlg._edit.client_id_edit.toolTip()
        assert "Dropbox App Console (https://www.dropbox.com/developers/apps)" in panel_tip
        assert "](" not in panel_tip
        assert "53682" in panel_tip
        # Test zh_CN
        set_language("zh_CN")
        dlg_zh = NetworkConnectionDialog()
        dlg_zh.scheme_combo.setCurrentText("dropbox")
        zh_tip = dlg_zh.client_id_edit.toolTip()
        assert "打开 Dropbox App 控制台 (https://www.dropbox.com/developers/apps)" in zh_tip
        assert "](" not in zh_tip
        assert "53682" in zh_tip
        assert "Submit" in zh_tip
        assert dlg_zh.oauth_help_label.toolTip() == zh_tip
        assert dlg_zh.client_secret_edit.toolTip() == zh_tip
        assert dlg_zh.oauth_btn.toolTip() == zh_tip
        assert dlg_zh.client_id_row_label.text() == "App Key："
        assert dlg_zh.client_secret_row_label.text() == "App Secret："

        # Test zh_TW
        set_language("zh_TW")
        dlg_tw = NetworkConnectionDialog()
        dlg_tw.scheme_combo.setCurrentText("dropbox")
        tw_tip = dlg_tw.client_id_edit.toolTip()
        assert "開啟 Dropbox App 主控台 (https://www.dropbox.com/developers/apps)" in tw_tip
        assert "](" not in tw_tip
        assert "53682" in tw_tip
        assert "Submit" in tw_tip
        assert dlg_tw.oauth_help_label.toolTip() == tw_tip
    finally:
        set_language("en")





