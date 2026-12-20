"""Per-protocol connect/disconnect commands and cm_RefreshNetwork (#320)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core.cmd_registry import reset_registry
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
from atbcmder.vfs.session_cache import VFSSessionCache
from tests._platform import pretend_platform

MW = "atbcmder.ui.main_window_network"


@pytest.fixture
def window(qtbot):
    reset_registry()
    win = MainWindow()
    qtbot.addWidget(win)
    win._skip_app_quit = True
    yield win
    reset_registry()


@pytest.mark.parametrize(
    ("command", "scheme"),
    [
        ("cm_FTPQuickConnect", "ftp"),
        ("cm_SFTPConnect", "sftp"),
        ("cm_SambaConnect", "smb"),
        ("cm_WebDAVConnect", "webdav"),
        ("cm_GDriveConnect", "gdrive"),
    ],
)
def test_connect_command_preselects_its_protocol(
    window: MainWindow, command: str, scheme: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pretend_platform(monkeypatch, "darwin")  # Samba mounting is macOS-only
    seen: list[str] = []

    def fake_exec(dlg: NetworkConnectionDialog) -> int:
        seen.append(dlg.scheme_combo.currentText())
        return 0

    with patch.object(NetworkConnectionDialog, "exec", fake_exec):
        window.command_registry.execute(command)
    assert seen == [scheme]
    assert window.command_registry.get_info(command).status == "implemented"


def test_disconnect_closes_the_active_panels_session(window: MainWindow) -> None:
    model = window.active_panel.current_model()
    model._path = "vfs://sftp://user@host/remote/dir"
    key = "sftp://user@host:22"
    with (
        patch.object(VFSSessionCache, "iter_session_items", return_value=[(key, MagicMock())]),
        patch.object(VFSSessionCache, "disconnect_key") as disconnect_key,
        patch.object(model, "navigate_to") as navigate_to,
    ):
        window.command_registry.execute("cm_SFTPDisconnect")
    disconnect_key.assert_called_once_with(key, "vfs://sftp://user@host/remote/dir")
    navigate_to.assert_called_once()


def test_disconnect_closes_the_only_session_of_that_protocol(window: MainWindow) -> None:
    window.active_panel.current_model()._path = "/tmp"
    sessions = [("smb://host:445/share", MagicMock()), ("sftp://other:22", MagicMock())]
    with (
        patch.object(VFSSessionCache, "iter_session_items", return_value=sessions),
        patch.object(VFSSessionCache, "disconnect_key") as disconnect_key,
        patch("PySide6.QtWidgets.QInputDialog.getItem") as get_item,
    ):
        window.command_registry.execute("cm_SambaDisconnect")
    disconnect_key.assert_called_once_with("smb://host:445/share", "")
    get_item.assert_not_called()


def test_disconnect_asks_when_several_sessions_match(window: MainWindow) -> None:
    window.active_panel.current_model()._path = "/tmp"
    sessions = [("ftp://a:21", MagicMock()), ("ftps://b:990", MagicMock())]
    with (
        patch.object(VFSSessionCache, "iter_session_items", return_value=sessions),
        patch.object(VFSSessionCache, "disconnect_key") as disconnect_key,
        patch("PySide6.QtWidgets.QInputDialog.getItem", return_value=("ftps://b:990", True)) as get_item,
    ):
        window.command_registry.execute("cm_FTPDisconnect")
    assert get_item.call_args.args[3] == ["ftp://a:21", "ftps://b:990"]
    disconnect_key.assert_called_once_with("ftps://b:990", "")


def test_disconnect_reports_when_nothing_matches(window: MainWindow) -> None:
    window.active_panel.current_model()._path = "/tmp"
    with (
        patch.object(VFSSessionCache, "iter_session_items", return_value=[("sftp://x:22", MagicMock())]),
        patch.object(VFSSessionCache, "disconnect_key") as disconnect_key,
        patch("atbcmder.ui.main_window_network.notify_in_window") as info,
    ):
        window.command_registry.execute("cm_WebDAVDisconnect")
    disconnect_key.assert_not_called()
    assert "WebDAV" in info.call_args.args[1]


def test_cancelled_choice_disconnects_nothing(window: MainWindow) -> None:
    window.active_panel.current_model()._path = "/tmp"
    sessions = [("gdrive://a", MagicMock()), ("gdrive://b", MagicMock())]
    with (
        patch.object(VFSSessionCache, "iter_session_items", return_value=sessions),
        patch.object(VFSSessionCache, "disconnect_key") as disconnect_key,
        patch("PySide6.QtWidgets.QInputDialog.getItem", return_value=("", False)),
    ):
        window.command_registry.execute("cm_GDriveDisconnect")
    disconnect_key.assert_not_called()


def test_refresh_network_reloads_drive_lists_and_menu(window: MainWindow) -> None:
    with (
        patch.object(window.left_panel, "_refresh_drive_list") as left,
        patch.object(window.right_panel, "_refresh_drive_list") as right,
        patch.object(window, "_rebuild_saved_connections_menu") as menu,
    ):
        window.command_registry.execute("cm_RefreshNetwork")
    left.assert_called_once()
    right.assert_called_once()
    menu.assert_called_once()


def test_network_browser_opens_the_connection_manager(window: MainWindow) -> None:
    with patch.object(MainWindow, "cmd_ManageConnections") as manage:
        window.command_registry.execute("cm_NetworkBrowser")
    manage.assert_called_once()


def test_session_key_matches_the_cache_key() -> None:
    assert VFSSessionCache.session_key("vfs://sftp://user@host/dir/file") == "sftp://user@host:22"
    assert VFSSessionCache.session_key("/Users/me") == ""


def test_disconnect_key_closes_and_forgets_the_session() -> None:
    driver = MagicMock()
    key = "sftp://user@example.invalid:22"
    with VFSSessionCache._lock:
        VFSSessionCache._sessions[key] = driver
    VFSSessionCache.disconnect_key(key)
    driver.close.assert_called_once()
    assert key not in dict(VFSSessionCache.iter_session_items())
