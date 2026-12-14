"""macOS-only features are hidden or refused on Linux (#423)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core.cmd_registry import reset_registry
from atbcmder.platform import file_manager
from atbcmder.platform.file_manager import (
    reveal_in_file_manager_label,
    reveal_paths_in_file_manager,
)
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.network_connection_dialog import available_schemes
from atbcmder.ui.tutorial.tutorial_steps import get_tutorial_steps
from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.samba_mounter import SambaMounter
from tests._platform import pretend_platform

NOTIFY = "atbcmder.platform.capabilities.notify_feature_unavailable"


def _make_window(qtbot) -> MainWindow:
    reset_registry()
    win = MainWindow()
    qtbot.addWidget(win)
    win._skip_app_quit = True
    return win


def _menu_texts(menu) -> list[str]:
    return [a.text() for a in menu.actions() if not a.isSeparator()]


@pytest.fixture
def linux_window(qtbot, monkeypatch: pytest.MonkeyPatch):
    pretend_platform(monkeypatch, "linux")
    win = _make_window(qtbot)
    yield win
    reset_registry()


@pytest.fixture
def macos_window(qtbot, monkeypatch: pytest.MonkeyPatch):
    pretend_platform(monkeypatch, "darwin")
    win = _make_window(qtbot)
    yield win
    reset_registry()


def test_linux_tools_menu_hides_clean_and_uninstall(linux_window: MainWindow) -> None:
    texts = _menu_texts(linux_window.tools_menu)
    assert "Clean System..." not in texts
    assert "Uninstall App..." not in texts
    assert "View Recently Modified Files/Folders..." in texts


def test_macos_tools_menu_keeps_clean_and_uninstall(macos_window: MainWindow) -> None:
    texts = _menu_texts(macos_window.tools_menu)
    assert "Clean System..." in texts
    assert "Uninstall App..." in texts


def test_linux_config_menu_hides_filesystem_access(linux_window: MainWindow) -> None:
    menus = [a.menu() for a in linux_window.menuBar().actions() if a.menu() is not None]
    all_texts = [text for menu in menus for text in _menu_texts(menu)]
    assert "Grant Filesystem Access" not in all_texts


@pytest.mark.parametrize(
    ("command", "title"),
    [
        ("cmd_CleanSystem", "Clean System"),
        ("cmd_UninstallApp", "Uninstall App"),
        ("cmd_GrantFilesystemAccess", "Grant Filesystem Access"),
        ("cmd_Share", "Share"),
        ("cmd_AirDrop", "AirDrop"),
        ("cmd_SambaConnect", "Samba"),
    ],
)
def test_linux_macos_only_commands_explain_instead_of_running(
    linux_window: MainWindow, command: str, title: str
) -> None:
    with patch(NOTIFY) as notify:
        getattr(linux_window, command)()
    notify.assert_called_once()
    assert notify.call_args.args[1] == title


def test_linux_connect_form_offers_no_smb(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_platform(monkeypatch, "linux")
    schemes = available_schemes()
    assert "smb" not in schemes
    assert {"ftp", "sftp", "webdav"} <= set(schemes)


def test_macos_connect_form_offers_smb(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_platform(monkeypatch, "darwin")
    assert "smb" in available_schemes()


def test_linux_samba_mounter_refuses_without_running_mount(monkeypatch: pytest.MonkeyPatch) -> None:
    pretend_platform(monkeypatch, "linux")
    mounter = SambaMounter(VFSURL("smb", "user", "", "server", 0, "/share"))
    with patch("subprocess.run") as run:
        assert mounter.connect() is False
    run.assert_not_called()
    assert "not available on Linux" in mounter.last_error


def test_linux_tutorial_skips_macos_only_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "linux")
    pretend_platform(monkeypatch, "linux")
    steps = get_tutorial_steps()
    ids = {step.id for step in steps}
    assert "system_cleaner" not in ids
    assert "app_uninstaller" not in ids
    assert "disk_analyzer" in ids
    advanced = next(step for step in steps if step.id == "advanced_portal")
    assert "SMB" not in advanced.description
    assert "Finder" not in advanced.description


@pytest.mark.parametrize(
    ("platform_name", "label"),
    [("darwin", "Reveal in Finder"), ("linux", "Show in File Manager")],
)
def test_reveal_label_follows_platform(platform_name: str, label: str) -> None:
    assert reveal_in_file_manager_label(platform_name) == label


def test_linux_reveal_uses_freedesktop_file_manager(tmp_path) -> None:
    target = tmp_path / "a.txt"
    target.write_text("x")
    ok = MagicMock(returncode=0)
    with patch.object(file_manager.subprocess, "run", return_value=ok) as run:
        assert reveal_paths_in_file_manager(
            [str(target)], platform_name="linux", which=lambda name: f"/usr/bin/{name}"
        )
    argv = run.call_args.args[0]
    assert argv[0] == "/usr/bin/dbus-send"
    assert "org.freedesktop.FileManager1" in " ".join(argv)
    assert target.as_uri() in " ".join(argv)


def test_linux_reveal_falls_back_to_opening_parent_folder(tmp_path) -> None:
    target = tmp_path / "a.txt"
    target.write_text("x")
    failed = MagicMock(returncode=1)
    with (
        patch.object(file_manager.subprocess, "run", return_value=failed),
        patch.object(file_manager.subprocess, "Popen") as popen,
    ):
        assert reveal_paths_in_file_manager(
            [str(target)], platform_name="linux", which=lambda name: f"/usr/bin/{name}"
        )
    assert popen.call_args.args[0] == ["/usr/bin/xdg-open", str(tmp_path)]


def test_reveal_skips_virtual_paths() -> None:
    with patch.object(file_manager.subprocess, "run") as run:
        assert not reveal_paths_in_file_manager(["vfs://sftp://host/x"], platform_name="linux")
    run.assert_not_called()
