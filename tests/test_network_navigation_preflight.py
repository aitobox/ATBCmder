# tests/test_network_navigation_preflight.py
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.file_panel import FilePanel
from atbcmder.vfs.session_cache import VFSSessionCache

@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])

@pytest.fixture(autouse=True)
def clean_session_cache():
    VFSSessionCache._temp_passwords.clear()
    yield
    VFSSessionCache._temp_passwords.clear()

def test_main_window_navigate_vfs_aborts_on_prompt_cancel(qapp):
    win = MagicMock(spec=MainWindow)
    win.active_panel = MagicMock()
    with patch("atbcmder.ui.network_credentials_helper.resolve_or_prompt_network_credentials", return_value=(False, "")):
        MainWindow._navigate_vfs(win, "vfs://sftp://user@host:22/")
    assert not win.active_panel.add_tab.called

def test_main_window_navigate_vfs_proceeds_on_prompt_accept(qapp):
    win = MagicMock(spec=MainWindow)
    win.active_panel = MagicMock()
    with patch("atbcmder.ui.network_credentials_helper.resolve_or_prompt_network_credentials", return_value=(True, "vfs://sftp://user@host:22/")):
        MainWindow._navigate_vfs(win, "vfs://sftp://user@host:22/")
    win.active_panel.add_tab.assert_called_once_with("vfs://sftp://user@host:22/")

def test_file_panel_drive_combo_changed_aborts_on_cancel(qapp):
    panel = MagicMock(spec=FilePanel)
    panel.drive_combo = MagicMock()
    panel.drive_combo.itemData.return_value = "vfs://sftp://user@nas:22/"
    model_mock = MagicMock()
    model_mock.current_path = "/home/user"
    panel.current_model.return_value = model_mock

    with patch("atbcmder.ui.network_credentials_helper.resolve_or_prompt_network_credentials", return_value=(False, "")):
        FilePanel._on_drive_combo_changed(panel, 1)

    assert not model_mock.navigate_to.called
    panel._sync_drive_combo_to_path.assert_called_once_with("/home/user")

def test_file_panel_drive_combo_changed_proceeds_on_accept(qapp):
    panel = MagicMock(spec=FilePanel)
    panel.drive_combo = MagicMock()
    panel.drive_combo.itemData.return_value = "vfs://sftp://user@nas:22/"
    model_mock = MagicMock()
    panel.current_model.return_value = model_mock

    with patch("atbcmder.ui.network_credentials_helper.resolve_or_prompt_network_credentials", return_value=(True, "vfs://sftp://user@nas:22/")):
        FilePanel._on_drive_combo_changed(panel, 1)

    model_mock.navigate_to.assert_called_once_with("vfs://sftp://user@nas:22/")
