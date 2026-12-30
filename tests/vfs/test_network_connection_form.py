"""
Category 4 Tests: Architecture, Shared UI Form & Advanced Settings, i18n
- Shared NetworkConnectionForm in network_connection_dialog.py & connection_manager_dialog.py
- Advanced connection parameters UI (verify_ssl, passive_mode, encoding, timeout) round-trip and scheme-aware visibility
- ConnectionTestWorker / _TestWorker passing advanced parameters to create_driver
- _on_oauth_finished calling VFSSessionCache.disconnect(f"vfs://{scheme}://{account}/")
- MainWindow._rebuild_saved_connections_menu icon mapping for all 8 schemes (including ftps, webdavs, dropbox)
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from atbcmder.vfs.connection_manager import ConnectionConfig
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog, ConnectionTestWorker
from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog, _EditPanel


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_shared_form_and_advanced_settings_roundtrip_and_visibility(qapp):
    """
    Both NetworkConnectionDialog and ConnectionManagerDialog._EditPanel must:
    1. Share the common NetworkConnectionForm implementation.
    2. Expose Advanced Settings controls (verify_ssl_cb, passive_cb, encoding_combo, timeout_spin).
    3. Round-trip verify_ssl, passive_mode, encoding, and timeout via load_conn()/build_config() and load()/build().
    4. Adjust visibility/enabled state of advanced settings based on protocol scheme.
    """
    from atbcmder.ui.network_connection_dialog import NetworkConnectionForm

    assert issubclass(_EditPanel, NetworkConnectionForm)

    cfg = ConnectionConfig(
        label="Custom FTPS",
        scheme="ftps",
        host="ftp.example.com",
        port=990,
        user="alice",
        password="secret",
        remote_path="/pub",
        save_password=False,
        verify_ssl=False,
        passive_mode=False,
        encoding="gbk",
        timeout=45,
    )

    with patch("atbcmder.vfs.connection_manager.ConnectionManager.get_password", return_value="secret"), \
         patch("atbcmder.vfs.connection_manager.ConnectionManager.get_client_credentials", return_value=("", "")), \
         patch("atbcmder.vfs.connection_manager.ConnectionManager.list_connections", return_value=[]):
        # 1. Test NetworkConnectionDialog
        quick_dlg = NetworkConnectionDialog(conn=cfg)
        assert isinstance(quick_dlg.form, NetworkConnectionForm)
        assert quick_dlg.verify_ssl_cb.isChecked() is False
        assert quick_dlg.passive_cb.isChecked() is False
        assert quick_dlg.encoding_combo.currentText() == "gbk"
        assert quick_dlg.timeout_spin.value() == 45

        built_quick = quick_dlg.build_config()
        assert built_quick.verify_ssl is False
        assert built_quick.passive_mode is False
        assert built_quick.encoding == "gbk"
        assert built_quick.timeout == 45

        # Scheme-dependent visibility/enabling checks on quick_dlg
        quick_dlg.scheme_combo.setCurrentText("ftps")
        assert quick_dlg.verify_ssl_cb.isEnabled() is True
        assert quick_dlg.passive_cb.isEnabled() is True
        assert quick_dlg.encoding_combo.isEnabled() is True
        assert quick_dlg.timeout_spin.isEnabled() is True

        quick_dlg.scheme_combo.setCurrentText("webdavs")
        assert quick_dlg.verify_ssl_cb.isEnabled() is True
        assert quick_dlg.passive_cb.isEnabled() is False
        assert quick_dlg.encoding_combo.isEnabled() is False
        assert quick_dlg.timeout_spin.isEnabled() is True

        quick_dlg.scheme_combo.setCurrentText("sftp")
        assert quick_dlg.verify_ssl_cb.isEnabled() is False
        assert quick_dlg.passive_cb.isEnabled() is False
        assert quick_dlg.encoding_combo.isEnabled() is False
        assert quick_dlg.timeout_spin.isEnabled() is True

        # 2. Test ConnectionManagerDialog._EditPanel
        mgr_dlg = ConnectionManagerDialog()
        mgr_dlg._edit.load(cfg)
        assert mgr_dlg._edit.verify_ssl_cb.isChecked() is False
        assert mgr_dlg._edit.passive_cb.isChecked() is False
        assert mgr_dlg._edit.encoding_combo.currentText() == "gbk"
        assert mgr_dlg._edit.timeout_spin.value() == 45

        built_mgr = mgr_dlg._edit.build()
        assert built_mgr.verify_ssl is False
        assert built_mgr.passive_mode is False
        assert built_mgr.encoding == "gbk"
        assert built_mgr.timeout == 45


def test_connection_test_worker_propagates_advanced_settings(qapp):
    """
    ConnectionTestWorker must pass verify_ssl, passive, encoding, and timeout
    to create_driver according to the scheme.
    """
    captured_kwargs = {}

    def fake_create_driver(url_obj, **kwargs):
        captured_kwargs.clear()
        captured_kwargs.update(kwargs)
        drv = MagicMock()
        drv.connect.return_value = True
        drv.is_connected = True
        return drv

    with patch("atbcmder.ui.network_connection_dialog.create_driver", side_effect=fake_create_driver):
        worker = ConnectionTestWorker(
            "vfs://ftps://alice@ftp.example.com:990/pub",
            "secret",
            verify_ssl=False,
            passive_mode=False,
            encoding="gbk",
            timeout=45,
        )
        worker.run()

    assert captured_kwargs.get("verify_ssl") is False
    assert captured_kwargs.get("passive") is False
    assert captured_kwargs.get("encoding") == "gbk"
    assert captured_kwargs.get("timeout") == 45


def test_on_oauth_finished_disconnects_vfs_session_cache(qapp):
    """
    _on_oauth_finished must call VFSSessionCache.disconnect(f"vfs://{scheme}://{account}/")
    instead of importing the non-existent vfs_session_cache.close.
    """
    with patch("atbcmder.vfs.connection_manager.ConnectionManager.list_connections", return_value=[]), \
         patch.object(QMessageBox, "information"):
        dlg = NetworkConnectionDialog()
        dlg.scheme_combo.setCurrentText("gdrive")
        with patch("atbcmder.vfs.session_cache.VFSSessionCache.disconnect") as mock_disconnect, \
             patch.object(dlg, "_update_oauth_status"):
            dlg._on_oauth_finished(True, "user@example.com", "")
            mock_disconnect.assert_called_once_with("vfs://gdrive://user@example.com/")


def test_rebuild_saved_connections_menu_all_scheme_icons(qapp):
    """
    MainWindow._rebuild_saved_connections_menu must display distinct icons for all 8 schemes:
    sftp, ftp, ftps, smb, webdav, webdavs, gdrive, dropbox (none falling back to 🔌).
    """
    from atbcmder.ui.main_window import MainWindow

    conns = [
        ConnectionConfig(label="L_sftp", scheme="sftp", host="h"),
        ConnectionConfig(label="L_ftp", scheme="ftp", host="h"),
        ConnectionConfig(label="L_ftps", scheme="ftps", host="h"),
        ConnectionConfig(label="L_smb", scheme="smb", host="h", remote_path="/share"),
        ConnectionConfig(label="L_webdav", scheme="webdav", host="h"),
        ConnectionConfig(label="L_webdavs", scheme="webdavs", host="h"),
        ConnectionConfig(label="L_gdrive", scheme="gdrive", user="u@g.com"),
        ConnectionConfig(label="L_dropbox", scheme="dropbox", user="u@d.com"),
    ]

    from PySide6.QtWidgets import QWidget
    dummy = QWidget()
    dummy._saved_connections_menu = QMenu(dummy)
    dummy._navigate_vfs = MagicMock()
    dummy.cmd_ManageConnections = MagicMock()

    with patch("atbcmder.vfs.connection_manager.ConnectionManager.list_connections", return_value=conns):
        MainWindow._rebuild_saved_connections_menu(dummy)

    actions = [a.text() for a in dummy._saved_connections_menu.actions() if not a.isSeparator()]
    assert any("🔒 L_ftps" in t for t in actions), f"Missing 🔒 for ftps in {actions}"
    assert any("🔐 L_webdavs" in t for t in actions), f"Missing 🔐 for webdavs in {actions}"
    assert any("📦 L_dropbox" in t for t in actions), f"Missing 📦 for dropbox in {actions}"
    assert not any("🔌" in t for t in actions), f"Unexpected fallback icon 🔌 in {actions}"


@pytest.mark.parametrize(
    "scheme", ["ftp", "ftps", "sftp", "smb", "webdav", "webdavs", "gdrive", "dropbox"]
)
def test_connection_details_title_stays_compact_and_top_aligned(qapp, scheme):
    """Issue #256: short forms (cloud schemes) must not stretch the title label.

    Surplus vertical space belongs below the form, not around "Connection Details".
    """
    with patch("atbcmder.vfs.connection_manager.ConnectionManager.get_password", return_value=""), \
         patch("atbcmder.vfs.connection_manager.ConnectionManager.get_client_credentials", return_value=("", "")), \
         patch("atbcmder.vfs.connection_manager.ConnectionManager.list_connections", return_value=[]):
        dlg = ConnectionManagerDialog()
        dlg.resize(760, 640)
        dlg.show()
        dlg._edit.scheme_combo.setCurrentText(scheme)
        qapp.processEvents()

        # The title lives in a compact header bar; surplus height must not stretch it.
        header = dlg._edit._header_bar
        title = dlg._edit._title_label
        assert header.height() <= header.sizeHint().height() + 4
        assert header.y() <= 4
        assert title.y() <= 4
        # Form rows sit directly under the header, not pushed down.
        assert dlg._edit.label_edit.mapTo(dlg._edit, dlg._edit.label_edit.rect().topLeft()).y() \
            < header.sizeHint().height() + 40
        # Hidden rows (password, private key, ...) must not leave gaps between
        # the visible Username/Account and Remote Path rows.
        edit = dlg._edit
        if scheme != "sftp":
            gap = edit.path_edit.mapTo(edit, edit.path_edit.rect().topLeft()).y() \
                - edit.user_edit.mapTo(edit, edit.user_edit.rect().topLeft()).y()
            visible_between = 1 if scheme not in ("gdrive", "dropbox") else 0  # password row
            assert gap < (2 + visible_between) * edit.user_edit.height() + 4
        dlg.close()
        dlg.deleteLater()

        quick = NetworkConnectionDialog()
        quick.resize(560, 700)
        quick.show()
        quick.form.scheme_combo.setCurrentText(scheme)
        qapp.processEvents()
        form = quick.form
        assert form.label_edit.mapTo(form, form.label_edit.rect().topLeft()).y() \
            < form.label_edit.sizeHint().height() + 20
        quick.close()
        quick.deleteLater()
