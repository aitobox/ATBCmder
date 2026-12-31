"""Changed advanced options of a saved connection must reach a session that is already open.

The options are timeout, passive mode, encoding and SSL verification. The dialogs, the
connection store, both session caches and the drivers are real. Only the network libraries and
``mount_smbfs`` are faked, so each test checks what they were told. The test of a running copy
uses a real loopback server instead. ``tests/conftest.py`` fakes the keychain.
"""

from __future__ import annotations

import ssl
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog, NetworkConnectionForm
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
    open_uri(conn.uri)
    assert [c.options["timeout"] for c in network.opened] == [42, 7]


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
