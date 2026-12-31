"""An open session must use the advanced options of the saved connection the user opened.

That includes options changed while it is open, and servers with several saved connections. The
options are timeout, passive mode, encoding and SSL verification. The dialogs, the connection
store, both session caches and the drivers are real. Only the network libraries and ``mount_smbfs``
are faked, so each test checks what they were told. The test of a running copy uses a real
loopback server instead. ``tests/conftest.py`` fakes the keychain.
"""

from __future__ import annotations

import ssl
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from atbcmder.core.fs_loaders import DirectoryLoader
from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.file_panel_tab import FilePanelTab
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog, NetworkConnectionForm
from atbcmder.ui.network_credentials_helper import resolve_or_prompt_network_credentials
from atbcmder.ui.sidebar_data import collect_locations_and_network
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager, CredentialStoreError
from atbcmder.vfs.ftp_vfs import FTPVFS
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from tests.vfs._helpers import (
    MiniFTPServer, Network, fake_network, ftp_server, open_panel, open_session, self_signed_tls,
)

HOST = "files.example.com"
PORTS = {"smb": 445, "sftp": 22, "ftp": 21, "ftps": 990, "webdav": 80, "webdavs": 443}
OLD: dict[str, Any] = {"timeout": 42, "passive_mode": False, "encoding": "gbk", "verify_ssl": False}
NEW: dict[str, Any] = {"timeout": 7, "passive_mode": True, "encoding": "big5", "verify_ssl": True}

# The options that matter to an open connection. The dialog disables the others.
LIVE = {
    "ftp": ["timeout", "passive_mode", "encoding"],
    "ftps": ["timeout", "passive_mode", "encoding", "verify_ssl"],
    "webdav": ["timeout"],
    "webdavs": ["timeout", "verify_ssl"],
}

both_routes = pytest.mark.parametrize("open_uri", [open_session, open_panel], ids=["session", "panel"])
both_buttons = pytest.mark.parametrize("button", ["Connect", "Save"])
live_protocols = pytest.mark.parametrize("scheme", list(LIVE))
connect_only_protocols = pytest.mark.parametrize("scheme", ["smb", "sftp"])


@pytest.fixture
def network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Network]:
    yield from fake_network(tmp_path, monkeypatch)


def save(scheme: str, **settings: Any) -> ConnectionConfig:
    conn = ConnectionConfig(**{
        "label": "saved", "scheme": scheme, "host": HOST, "port": PORTS[scheme], "user": "alice",
        "password": "secret", "save_password": True, "remote_path": "/share", **OLD, **settings,
    })
    assert ConnectionManager().add_connection(conn)
    return conn


def stored(label: str = "saved") -> ConnectionConfig:
    conn = ConnectionManager().get_connection(label)
    assert conn is not None
    return conn


def fill_in(form: NetworkConnectionForm, **changes: Any) -> None:
    """Change these settings with the controls of the form, which must not be disabled."""
    controls: dict[str, tuple[Any, str]] = {
        "label": (form.label_edit, "setText"),
        "host": (form.host_edit, "setText"),
        "password": (form.pass_edit, "setText"),
        "save_password": (form.remember_cb, "setChecked"),
        "timeout": (form.timeout_spin, "setValue"),
        "passive_mode": (form.passive_cb, "setChecked"),
        "encoding": (form.encoding_combo, "setCurrentText"),
        "verify_ssl": (form.verify_ssl_cb, "setChecked"),
    }
    for name, value in changes.items():
        control, setter = controls[name]
        assert control.isEnabledTo(form), f"{name} is disabled for {form.scheme_combo.currentText()}"
        getattr(control, setter)(value)


@pytest.fixture
def edit(qtbot: QtBot) -> Callable[..., None]:
    """Change the saved connection in Connection Manager and press Connect or Save."""

    def run(button: str, *, saved: str = "saved", **changes: Any) -> None:
        dlg = ConnectionManagerDialog()
        qtbot.addWidget(dlg)
        dlg._populate_list(select_label=saved)
        assert dlg._edit.label_edit.text() == saved
        fill_in(dlg._edit, **changes)
        {"Connect": dlg._btn_connect, "Save": dlg._btn_save}[button].click()
        assert bool(dlg.connect_uri) == (button == "Connect")

    return run


@pytest.fixture
def quick_connect(qtbot: QtBot) -> Callable[..., str]:
    """Fill in Quick Connect, press Connect or Save Connection and return the address it opens."""

    def run(conn: ConnectionConfig, button: str = "Connect", **changes: Any) -> str:
        dlg = NetworkConnectionDialog()
        qtbot.addWidget(dlg)
        dlg.load_conn(conn)
        fill_in(dlg.form, **changes)
        {"Connect": dlg.connect_btn, "Save": dlg.save_btn}[button].click()
        return dlg.result_url

    return run


# ── changed options ────────────────────────────────────────────────────────

@both_routes
@both_buttons
@pytest.mark.parametrize(("scheme", "option"), [(s, option) for s, options in LIVE.items() for option in options])
def test_changed_option_opens_a_new_connection_and_leaves_the_old_one_running(
    network: Network, edit: Callable[..., None], scheme: str, option: str, button: str,
    open_uri: Callable[[str], Any],
) -> None:
    conn = save(scheme)
    held = open_uri(conn.uri)  # as a running copy holds it
    edit(button, **{option: NEW[option]})
    assert open_uri(conn.uri) is not held
    old, new = network.opened
    assert new.options == {**old.options, option: NEW[option]}
    assert not old.closed


@both_buttons
@pytest.mark.parametrize("scheme", ["ftps", "webdavs"])
def test_verification_turned_on_reaches_both_caches(
    network: Network, edit: Callable[..., None], scheme: str, button: str,
) -> None:
    """Panels connect through VFSManager first and VFSSessionCache second."""
    conn = save(scheme)
    open_session(conn.uri)
    open_panel(conn.uri)
    edit(button, verify_ssl=True)
    assert stored().verify_ssl is True
    open_session(conn.uri)
    open_panel(conn.uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [False, False, True, True]


@both_routes
@both_buttons
@live_protocols
def test_new_connection_is_kept_for_the_operations_after_it(
    network: Network, edit: Callable[..., None], scheme: str, button: str, open_uri: Callable[[str], Any],
) -> None:
    conn = save(scheme)
    open_uri(conn.uri)
    edit(button, timeout=7)
    assert open_uri(conn.uri) is open_uri(conn.uri)
    assert len(network.opened) == 2


@both_routes
@both_buttons
@live_protocols
def test_connection_started_before_the_edit_is_not_reused(
    network: Network, edit: Callable[..., None], scheme: str, button: str, open_uri: Callable[[str], Any],
) -> None:
    """The user edits the connection while a slow connection attempt is still running."""
    conn = save(scheme)
    network.while_connecting = lambda: edit(button, timeout=7)
    open_uri(conn.uri)
    held = open_uri(conn.uri)
    assert [c.options["timeout"] for c in network.opened] == [42, 7]
    edit(button)
    assert open_uri(conn.uri) is held


@both_routes
@pytest.mark.parametrize("save_password", [True, False], ids=["remembered", "not-remembered"])
@both_buttons
@pytest.mark.parametrize("scheme", ["ftps", "webdavs"])
def test_new_connection_can_still_log_in(
    network: Network, edit: Callable[..., None], scheme: str, button: str, save_password: bool,
    open_uri: Callable[[str], Any],
) -> None:
    """Without "Remember password", only the open connection still knows the password."""
    conn = save(scheme)
    open_uri(conn.uri)
    edit(button, verify_ssl=True, save_password=save_password)
    open_uri(conn.uri)
    assert [c.password for c in network.opened] == ["secret", "secret"]


@both_routes
@both_buttons
def test_new_connection_uses_a_password_changed_at_the_same_time(
    network: Network, edit: Callable[..., None], button: str, open_uri: Callable[[str], Any],
) -> None:
    conn = save("ftps")
    open_uri(conn.uri)
    edit(button, verify_ssl=True, password="changed", save_password=False)
    open_uri(conn.uri)
    assert [c.password for c in network.opened] == ["secret", "changed"]


@both_buttons
def test_new_connection_uses_the_changed_password_if_the_keychain_refuses_it(
    network: Network, edit: Callable[..., None], monkeypatch: pytest.MonkeyPatch, button: str,
) -> None:
    conn = save("ftps")
    open_session(conn.uri)

    def refuse(*_args: Any) -> None:
        raise CredentialStoreError("locked")

    monkeypatch.setattr(ConnectionManager, "_save_all_passwords", refuse)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: None)
    edit(button, verify_ssl=True, password="changed")
    open_session(conn.uri)
    assert [c.password for c in network.opened] == ["secret", "changed"]


@both_routes
@both_buttons
def test_connection_moved_to_a_server_that_is_already_open(
    network: Network, edit: Callable[..., None], button: str, open_uri: Callable[[str], Any],
) -> None:
    save("ftps", host="old.example.com", **NEW)
    uri = f"vfs://ftps://alice@{HOST}:990/share"
    VFSSessionCache.register_temp_password(uri, "secret")
    open_uri(uri)  # not saved yet, so with the default options
    edit(button, host=HOST)
    open_uri(uri)
    assert [c.options["encoding"] for c in network.opened] == ["utf-8", "big5"]


@both_routes
def test_saving_over_it_in_quick_connect_applies_the_options_too(
    network: Network, quick_connect: Callable[..., str], monkeypatch: pytest.MonkeyPatch,
    open_uri: Callable[[str], Any],
) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    conn = save("ftps")
    open_uri(conn.uri)
    quick_connect(conn, "Save", verify_ssl=True)
    open_uri(conn.uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [False, True]


# ── a copy is running ──────────────────────────────────────────────────────

@pytest.fixture
def ftps_server(tmp_path: Path) -> Iterator[MiniFTPServer]:
    """A real server on this computer, with a certificate that nobody trusts."""
    VFSManager.reset_instance()
    VFSSessionCache.close_all()
    yield from ftp_server("350", self_signed_tls(tmp_path))
    VFSManager.reset_instance()
    VFSSessionCache.close_all()


@both_routes
@both_buttons
def test_running_copy_finishes_and_only_the_next_operation_checks_the_certificate(
    ftps_server: MiniFTPServer, edit: Callable[..., None], tmp_path: Path, button: str,
    open_uri: Callable[[str], Any],
) -> None:
    content = bytes(range(256)) * 4096
    ftps_server.files["/a.bin"] = content
    conn = save("ftps", host="127.0.0.1", port=ftps_server.port, passive_mode=True)
    copied = tmp_path / "a.bin"

    def copy() -> None:
        source = open_uri(conn.uri)
        if isinstance(source, FTPVFS):
            source.download("/a.bin", str(copied))
        else:
            source.download_file("/a.bin", str(copied))

    ftps_server.hold_retr()
    running = threading.Thread(target=copy, daemon=True)
    running.start()
    assert ftps_server.retr_started.wait(10)
    edit(button, verify_ssl=True)
    assert running.is_alive()
    ftps_server.release_retr()
    running.join(10)
    assert copied.read_bytes() == content

    logins = ftps_server.sent("USER")
    with pytest.raises((ssl.SSLCertVerificationError, AssertionError), match="CERTIFICATE_VERIFY_FAILED"):
        open_uri(conn.uri)
    assert ftps_server.sent("USER") == logins  # stopped before the password was sent


# ── nothing to apply ───────────────────────────────────────────────────────

@both_routes
@both_buttons
@pytest.mark.parametrize("change", [{}, {"label": "renamed"}, {"password": "changed"}], ids=["none", "label", "password"])
@pytest.mark.parametrize("scheme", list(PORTS))
def test_unchanged_options_keep_the_open_connection(
    network: Network, edit: Callable[..., None], scheme: str, change: dict[str, Any], button: str,
    open_uri: Callable[[str], Any],
) -> None:
    conn = save(scheme)
    held = open_uri(conn.uri)
    edit(button, **change)
    reopened = open_uri(conn.uri)
    assert scheme == "smb" or reopened is held  # an SMB panel uses the mounted folder
    assert len(network.opened) == 1
    assert not network.opened[0].closed


@both_routes
@both_buttons
@connect_only_protocols
def test_new_timeout_leaves_a_connected_session_open(
    network: Network, edit: Callable[..., None], scheme: str, button: str, open_uri: Callable[[str], Any],
) -> None:
    """The timeout only limits connecting, so there is no reason to unmount or log in again."""
    conn = save(scheme)
    open_uri(conn.uri)
    edit(button, timeout=7)
    open_uri(conn.uri)
    assert stored().timeout == 7
    assert len(network.opened) == 1
    assert not network.opened[0].closed


@both_routes
@both_buttons
def test_other_servers_stay_connected(
    network: Network, edit: Callable[..., None], button: str, open_uri: Callable[[str], Any],
) -> None:
    conn = save("ftps")
    other = save("ftps", label="other", host="other.example.com")
    open_uri(conn.uri)
    held = open_uri(other.uri)
    edit(button, verify_ssl=True)
    assert open_uri(other.uri) is held


@both_routes
@both_buttons
def test_saving_the_server_of_an_open_connection_with_its_options_keeps_it(
    network: Network, edit: Callable[..., None], button: str, open_uri: Callable[[str], Any],
) -> None:
    """The options an unsaved server was opened with are the defaults of a saved connection."""
    defaults = {name: getattr(ConnectionConfig(), name) for name in OLD}
    save("ftps", host="old.example.com", **defaults)
    uri = f"vfs://ftps://alice@{HOST}:990/share"
    VFSSessionCache.register_temp_password(uri, "secret")
    held = open_uri(uri)
    edit(button, host=HOST)
    assert open_uri(uri) is held


# ── Quick Connect options are in use for the server ────────────────────────

@both_routes
def test_save_leaves_a_quick_connect_session_its_own_options(
    network: Network, edit: Callable[..., None], quick_connect: Callable[..., str],
    open_uri: Callable[[str], Any],
) -> None:
    conn = save("ftps")
    held = open_uri(quick_connect(conn, timeout=99))
    edit("Save", timeout=7)
    assert open_uri(conn.uri) is held


@both_routes
def test_connect_ends_the_quick_connect_options(
    network: Network, edit: Callable[..., None], quick_connect: Callable[..., str],
    open_uri: Callable[[str], Any],
) -> None:
    conn = save("ftps")
    open_uri(quick_connect(conn, timeout=99))
    edit("Connect", timeout=7)
    open_uri(conn.uri)
    assert [c.options["timeout"] for c in network.opened] == [99, 7]


# ── several saved connections to one server ────────────────────────────────

def save_two(scheme: str, **settings: Any) -> str:
    """Save "first" with the old options and "second" with the new ones; return their address."""
    first = save(scheme, label="first", **settings)
    second = save(scheme, label="second", **{**NEW, **settings})
    assert first.uri == second.uri
    return first.uri


def options_of(scheme: str, saved: dict[str, Any]) -> dict[str, Any]:
    options = {name: saved[name] for name in LIVE[scheme]}
    return {**options, "verify_ssl": saved["verify_ssl"]} if scheme == "webdav" else options


def _open_from_menu(qtbot: QtBot, label: str, _folder: Path) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window._skip_app_quit = True
    window._rebuild_saved_connections_menu()
    with patch.object(window.active_panel, "add_tab") as add_tab:
        next(a for a in window._saved_connections_menu.actions() if a.text().endswith(label)).trigger()
    add_tab.assert_called_once()


def _open_from_drive_list(qtbot: QtBot, label: str, folder: Path) -> None:
    panel = FilePanel(str(folder))
    qtbot.addWidget(panel)
    with patch.object(panel.current_model(), "navigate_to") as navigate_to:
        combo = panel.drive_combo
        combo.setCurrentIndex(next(i for i in range(combo.count()) if combo.itemText(i).endswith(f"] {label}")))
    navigate_to.assert_called_once()


def _open_from_sidebar(_qtbot: QtBot, label: str, _folder: Path) -> None:
    _, items = collect_locations_and_network(platform_name="darwin", partitions=[])
    tab = MagicMock(spec=FilePanelTab, model=MagicMock())
    FilePanelTab._on_sidebar_item_selected(tab, next(i for i in items if i.label.startswith(label)))
    tab.model.navigate_to.assert_called_once()


def _open_from_manager(qtbot: QtBot, label: str, _folder: Path) -> None:
    dlg = ConnectionManagerDialog()
    qtbot.addWidget(dlg)
    dlg._populate_list(select_label=label)
    dlg._btn_connect.click()
    assert dlg.connect_uri


every_place = pytest.mark.parametrize(
    "open_from", [_open_from_menu, _open_from_drive_list, _open_from_sidebar, _open_from_manager],
)


@pytest.fixture
def open_saved(qtbot: QtBot, tmp_path: Path) -> Callable[[str], None]:
    return lambda label: _open_from_sidebar(qtbot, label, tmp_path)


@every_place
@both_routes
@live_protocols
def test_each_saved_connection_is_opened_with_its_own_options(
    qtbot: QtBot, network: Network, tmp_path: Path, scheme: str, open_uri: Callable[[str], Any],
    open_from: Callable[[QtBot, str, Path], None],
) -> None:
    uri = save_two(scheme)
    open_from(qtbot, "first", tmp_path)
    held = open_uri(uri)
    open_from(qtbot, "second", tmp_path)
    assert open_uri(uri) is not held
    assert [c.options for c in network.opened] == [options_of(scheme, OLD), options_of(scheme, NEW)]
    assert not network.opened[0].closed  # a running copy may still use it


@both_routes
@connect_only_protocols
def test_timeout_of_the_opened_connection_is_used_to_connect(
    network: Network, open_saved: Callable[[str], None], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    uri = save_two(scheme)
    open_saved("second")
    open_uri(uri)
    open_saved("first")
    open_uri(uri)
    assert [c.options["timeout"] for c in network.opened] == [7]  # the session stays open
    assert not network.opened[0].closed


@both_routes
@live_protocols
def test_opening_another_connection_with_the_same_options_keeps_the_session(
    network: Network, open_saved: Callable[[str], None], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    uri = save_two(scheme, **OLD)
    open_saved("first")
    held = open_uri(uri)
    open_saved("second")
    assert open_uri(uri) is held


@both_routes
@both_buttons
def test_editing_the_opened_connection_applies_and_editing_the_other_does_not(
    network: Network, edit: Callable[..., None], open_saved: Callable[[str], None], button: str,
    open_uri: Callable[[str], Any],
) -> None:
    uri = save_two("ftps")
    open_saved("second")
    held = open_uri(uri)
    edit("Save", saved="first", timeout=99)
    assert open_uri(uri) is held
    edit(button, saved="second", timeout=55)
    assert open_uri(uri) is not held
    assert [c.options["timeout"] for c in network.opened] == [7, 55]


@both_routes
def test_renamed_connection_is_still_the_opened_one(
    network: Network, edit: Callable[..., None], open_saved: Callable[[str], None],
    open_uri: Callable[[str], Any],
) -> None:
    uri = save_two("ftps")
    open_saved("second")
    held = open_uri(uri)
    edit("Save", saved="second", label="renamed")
    assert open_uri(uri) is held
    edit("Save", saved="renamed", timeout=55)
    open_uri(uri)
    assert [c.options["encoding"] for c in network.opened] == ["big5", "big5"]
    assert network.opened[-1].options["timeout"] == 55


@both_routes
@pytest.mark.parametrize("change", ["deleted", "moved"])
def test_session_of_a_connection_that_is_gone_is_not_reused_for_another(
    network: Network, edit: Callable[..., None], open_saved: Callable[[str], None], change: str,
    open_uri: Callable[[str], Any],
) -> None:
    uri = save_two("ftps")
    open_saved("first")
    held = open_uri(uri)
    if change == "deleted":
        ConnectionManager().delete_connection("first")
        assert open_uri(uri) is held  # nobody opened the other one yet
    else:
        edit("Save", saved="first", host="other.example.com")
    open_saved("second")
    open_uri(uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [False, True]


@both_routes
@pytest.mark.parametrize("order", [("first", "second"), ("second", "first")])
def test_connections_are_replaced_by_quick_connect_and_back(
    network: Network, open_saved: Callable[[str], None], quick_connect: Callable[..., str],
    order: tuple[str, str], open_uri: Callable[[str], Any],
) -> None:
    uri = save_two("ftp")
    open_saved(order[0])
    open_uri(quick_connect(stored(order[0]), timeout=99))
    open_saved(order[1])
    open_uri(uri)
    assert [c.options["timeout"] for c in network.opened] == [99, stored(order[1]).timeout]


# ── certificate checks with several saved connections ──────────────────────

tls_protocols = pytest.mark.parametrize("scheme", ["ftps", "webdavs"])


def browse(uri: str) -> bool:
    """List the folder as a panel does: through one session cache, then through the other one."""
    loader = DirectoryLoader(uri, show_hidden=False)
    loader._load_network_vfs()
    return not loader._has_error


@both_routes
@tls_protocols
def test_checks_stay_on_while_a_connection_that_has_them_on_is_open(
    network: Network, open_saved: Callable[[str], None], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    """Both share one session. Its certificate has passed, so the other one works with checks as well."""
    uri = save_two(scheme)
    open_saved("second")
    open_uri(uri)
    open_saved("first")
    open_uri(uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [True, True]
    assert network.opened[-1].options["timeout"] == 42  # all other options are its own


@tls_protocols
def test_checks_stay_on_if_the_other_one_is_opened_while_still_connecting(
    network: Network, open_saved: Callable[[str], None], scheme: str,
) -> None:
    uri = save_two(scheme)
    open_saved("second")
    network.while_connecting = lambda: open_saved("first")
    open_session(uri)
    open_session(uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [True, True]


@tls_protocols
def test_connection_that_failed_the_check_does_not_block_the_other_one(
    network: Network, open_saved: Callable[[str], None], scheme: str,
) -> None:
    uri = save_two(scheme)
    network.untrusted = True
    open_saved("second")
    assert not browse(uri)
    assert all(c.options["verify_ssl"] for c in network.opened)
    network.opened.clear()
    open_saved("first")
    assert browse(uri)
    open_session(uri)
    assert {c.options["verify_ssl"] for c in network.opened} == {False}


@tls_protocols
def test_checks_stay_on_if_a_checked_connection_is_lost(
    network: Network, open_saved: Callable[[str], None], scheme: str,
) -> None:
    """Its tabs are still open, and somebody may have taken the place of the server."""
    uri = save_two(scheme)
    open_saved("second")
    assert browse(uri)
    network.untrusted = True
    VFSManager.get_instance().remove_from_cache(uri)
    assert not browse(uri)
    network.opened.clear()
    open_saved("first")
    assert not browse(uri)
    assert network.opened and all(c.options["verify_ssl"] for c in network.opened)


@tls_protocols
def test_failed_check_is_not_retried_without_one(
    network: Network, open_saved: Callable[[str], None], scheme: str,
) -> None:
    uri = save_two(scheme)
    network.untrusted = True
    open_saved("first")
    open_session(uri)
    open_saved("second")
    for _ in range(2):
        assert VFSSessionCache.get_or_connect(uri) is None
    assert [c.options["verify_ssl"] for c in network.opened] == [False, True, True]
    open_saved("first")
    open_session(uri)
    assert network.opened[-1].options["verify_ssl"] is False


@both_routes
@tls_protocols
@pytest.mark.parametrize("checked", ["first", "second"])
def test_checks_are_on_if_only_the_address_is_known(
    network: Network, scheme: str, checked: str, open_uri: Callable[[str], Any],
) -> None:
    """A restored tab does not tell which saved connection it was opened from."""
    save(scheme, label="first", verify_ssl=checked == "first")
    conn = save(scheme, label="second", verify_ssl=checked == "second")
    open_uri(conn.uri)
    assert network.opened[0].options["verify_ssl"] is True


@both_routes
@tls_protocols
def test_checks_stay_on_for_a_restored_tab(
    network: Network, open_saved: Callable[[str], None], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    uri = save_two(scheme)
    held = open_uri(uri)  # with the options of "first", but with checks
    open_saved("first")
    assert open_uri(uri) is held
    assert [c.options["verify_ssl"] for c in network.opened] == [True]


@both_routes
@tls_protocols
def test_checks_of_a_connection_nobody_opened_do_not_count(
    network: Network, edit: Callable[..., None], open_saved: Callable[[str], None], scheme: str,
    open_uri: Callable[[str], Any],
) -> None:
    uri = save_two(scheme)
    save(scheme, label="third", verify_ssl=True)
    open_saved("second")
    open_uri(uri)
    edit("Save", saved="second", verify_ssl=False)
    open_uri(uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [True, False]


@both_routes
@pytest.mark.parametrize("by_key", [False, True], ids=["disconnect", "disconnect_key"])
def test_disconnecting_forgets_which_connection_was_opened(
    network: Network, open_saved: Callable[[str], None], by_key: bool, open_uri: Callable[[str], Any],
) -> None:
    uri = save_two("ftps")
    open_saved("second")
    open_uri(uri)
    if by_key:
        VFSSessionCache.disconnect_key(VFSSessionCache.session_key(uri), uri)
    else:
        VFSSessionCache.disconnect(uri)
    open_saved("first")
    open_uri(uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [True, False]


# ── the saved connection has no user name ──────────────────────────────────

@pytest.fixture
def prompt(monkeypatch: pytest.MonkeyPatch) -> Callable[..., str]:
    """Open this address, enter "bob" and a password in the prompt and return the address to browse."""

    def run(uri: str, *, remember: bool = False) -> str:
        dialog = SimpleNamespace(
            exec=lambda: True, password=lambda: "secret", username=lambda: "bob", save_password=lambda: remember,
        )
        monkeypatch.setattr("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog", lambda **_kwargs: dialog)
        monkeypatch.setattr("atbcmder.ui.network_credentials_helper._safe_delete_later", lambda _dialog: None)
        proceed, target = resolve_or_prompt_network_credentials(None, uri)
        assert proceed and "bob@" in target
        return target

    return run


@both_routes
@pytest.mark.parametrize("scheme", ["ftps", "webdav", "webdavs"])  # FTP without a name is anonymous
@pytest.mark.parametrize("remember", [False, True], ids=["not-remembered", "remembered"])
def test_options_are_kept_when_the_user_name_is_entered_in_the_prompt(
    network: Network, prompt: Callable[..., str], scheme: str, remember: bool, open_uri: Callable[[str], Any],
) -> None:
    conn = save(scheme, user="", password="", save_password=False)
    VFSSessionCache.open_saved(conn.uri, conn.label)
    open_uri(prompt(conn.uri, remember=remember))
    assert [c.options for c in network.opened] == [options_of(scheme, OLD)]


@both_routes
def test_editing_it_applies_to_the_session_with_the_entered_name(
    network: Network, prompt: Callable[..., str], edit: Callable[..., None], open_uri: Callable[[str], Any],
) -> None:
    conn = save("ftps", user="", password="", save_password=False)
    VFSSessionCache.open_saved(conn.uri, conn.label)
    uri = prompt(conn.uri)
    open_uri(uri)
    edit("Save", verify_ssl=True)
    open_uri(uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [False, True]


@both_routes
def test_its_options_are_not_used_for_a_name_nobody_entered_for_it(
    network: Network, prompt: Callable[..., str], open_uri: Callable[[str], Any],
) -> None:
    conn = save("ftps", user="", password="", save_password=False)
    VFSSessionCache.open_saved(conn.uri, conn.label)
    prompt(conn.uri)
    open_uri(f"vfs://ftps://carol@{HOST}:990/share")
    assert network.opened[0].options["verify_ssl"] is True
