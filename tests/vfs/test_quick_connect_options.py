"""An unsaved Quick Connect must use the advanced options its dialog shows.

They apply to that server and this session only. The dialog, the connection store, both
session caches and the drivers are real. Only the network libraries and ``mount_smbfs`` are
faked, so each test checks what they were told. ``tests/conftest.py`` fakes the keychain.
"""

from __future__ import annotations

import ssl
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from pytestqt.qtbot import QtBot

from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.file_panel_tab import FilePanelTab
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
from atbcmder.ui.network_credentials_helper import resolve_or_prompt_network_credentials
from atbcmder.ui.sidebar_data import collect_locations_and_network
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager, WebDAVFileSystem
from tests._platform import pretend_platform

HOST = "files.example.com"
PORTS = {"smb": 445, "sftp": 22, "ftp": 21, "ftps": 990, "webdav": 80, "webdavs": 443}

# Every option differs from the dialog's defaults, so a dropped one is noticed.
CUSTOM: dict[str, Any] = {"timeout": 42, "passive_mode": False, "encoding": "gbk", "verify_ssl": False}
DEFAULTS: dict[str, Any] = {"timeout": 15, "passive_mode": True, "encoding": "utf-8", "verify_ssl": True}

# The options each protocol passes to its network library.
USED = {
    "smb": ["timeout"],
    "sftp": ["timeout"],
    "ftp": ["timeout", "passive_mode", "encoding"],
    "ftps": ["timeout", "passive_mode", "encoding", "verify_ssl"],
    "webdav": ["timeout", "verify_ssl"],
    "webdavs": ["timeout", "verify_ssl"],
}


def expected(scheme: str, options: dict[str, Any]) -> dict[str, Any]:
    wanted = {name: options[name] for name in USED[scheme]}
    if scheme == "webdav":
        wanted["verify_ssl"] = True  # the dialog disables the checkbox for this protocol
    return wanted


class Connection:
    """One connection a driver opened, and the options its network library was given."""

    def __init__(self, host: str, read_options: Callable[[], dict[str, Any]]) -> None:
        self.host = host
        self._read_options = read_options
        self.closed = False

    @property
    def options(self) -> dict[str, Any]:
        return self._read_options()


class Network:
    """Records every connection the drivers open."""

    def __init__(self) -> None:
        self.opened: list[Connection] = []
        self.while_connecting: Callable[[], None] | None = None

    def add(self, host: str, read_options: Callable[[], dict[str, Any]]) -> Connection:
        connection = Connection(host, read_options)
        self.opened.append(connection)
        hook, self.while_connecting = self.while_connecting, None
        if hook:
            hook()
        return connection


@pytest.fixture
def network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Network]:
    net = Network()

    class FakeFTP:
        sock = None
        lastresp = "230"

        def __init__(self, *, timeout: float = 0, encoding: str = "utf-8",
                     context: ssl.SSLContext | None = None) -> None:
            self.timeout, self.encoding, self.context = timeout, encoding, context
            self.passive = True
            self.connection: Connection | None = None

        def connect(self, host: str, port: int = 0, timeout: float | None = None) -> None:
            if timeout is not None:
                self.timeout = timeout
            self.connection = net.add(host, self._options)

        def _options(self) -> dict[str, Any]:
            options = {"timeout": self.timeout, "passive_mode": self.passive, "encoding": self.encoding}
            if isinstance(self, FakeFTPS):
                assert self.context is not None, "FTPS without a context never verifies"
                options["verify_ssl"] = self.context.verify_mode == ssl.CERT_REQUIRED
            return options

        def set_pasv(self, passive: bool) -> None:
            self.passive = passive

        def login(self, *_args: str) -> None: ...

        def prot_p(self) -> None: ...

        def close(self) -> None:
            if self.connection:
                self.connection.closed = True

        quit = close

    class FakeFTPS(FakeFTP):
        pass

    monkeypatch.setattr("ftplib.FTP", FakeFTP)
    monkeypatch.setattr("ftplib.FTP_TLS", FakeFTPS)
    monkeypatch.setattr("fsspec.implementations.ftp.FTP", FakeFTP)

    def fake_ssh_client() -> MagicMock:
        client = MagicMock()

        def connect(hostname: str, **kwargs: Any) -> None:
            connection = net.add(hostname, lambda: {"timeout": kwargs.get("timeout")})
            client.close.side_effect = lambda: setattr(connection, "closed", True)

        client.connect.side_effect = connect
        return client

    monkeypatch.setattr("paramiko.SSHClient", fake_ssh_client)

    def fake_webdav_client(options: dict[str, Any]) -> MagicMock:
        client = MagicMock()
        connection = net.add(
            options["webdav_hostname"].split("://")[1].split(":")[0],
            lambda: {"timeout": options["webdav_timeout"], "verify_ssl": client.verify},
        )
        client.session.close.side_effect = lambda: setattr(connection, "closed", True)
        return client

    monkeypatch.setattr("webdav3.client.Client", fake_webdav_client)

    def fake_run(cmd: list[str], **kwargs: Any) -> MagicMock:
        if cmd[0] == "mount_smbfs":
            net.add(cmd[1].split("@")[-1].split("/")[0], lambda: {"timeout": kwargs["timeout"]})
            return MagicMock(returncode=0, stdout=b"", stderr=b"")
        return MagicMock(returncode=0, stdout="", stderr="")

    pretend_platform(monkeypatch, "darwin")  # Samba mounting is macOS-only
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("subprocess.run", fake_run)

    from atbcmder.vfs.sftp_fsspec import ATBSFTPFileSystem

    def forget_everything() -> None:
        VFSSessionCache.close_all()
        VFSSessionCache._temp_passwords.clear()
        VFSManager.reset_instance()
        ATBSFTPFileSystem.clear_instance_cache()
        WebDAVFileSystem.clear_instance_cache()

    forget_everything()
    yield net
    forget_everything()


@pytest.fixture
def quick_connect(qtbot: QtBot, network: Network) -> Callable[..., str]:
    """Fill in the Quick Connect dialog, press Connect and return the address it opens."""

    def connect(scheme: str, *, host: str = HOST, port: int = 0, user: str = "alice", **options: Any) -> str:
        dlg = NetworkConnectionDialog()
        qtbot.addWidget(dlg)
        dlg.scheme_combo.setCurrentText(scheme)
        assert dlg.scheme_combo.currentText() == scheme
        dlg.host_edit.setText(host)
        if port:
            dlg.port_edit.setText(str(port))
        dlg.user_edit.setText(user)
        dlg.pass_edit.setText("secret")
        dlg.path_edit.setText("/share")
        shown = {**DEFAULTS, **options}
        dlg.timeout_spin.setValue(shown["timeout"])
        dlg.passive_cb.setChecked(shown["passive_mode"])
        dlg.encoding_combo.setCurrentText(shown["encoding"])
        dlg.verify_ssl_cb.setChecked(shown["verify_ssl"])
        dlg.do_connect()
        assert dlg.result_url
        return dlg.result_url

    return connect


def uri_for(scheme: str, *, host: str = HOST, port: int = 0, user: str = "alice") -> str:
    return f"vfs://{scheme}://{user}@{host}:{port or PORTS[scheme]}/share"


def save(scheme: str, **settings: Any) -> ConnectionConfig:
    conn = ConnectionConfig(**{
        "label": "saved", "scheme": scheme, "host": HOST, "port": PORTS[scheme], "user": "alice",
        "password": "secret", "save_password": True, "remote_path": "/share", **settings,
    })
    assert ConnectionManager().add_connection(conn)
    return conn


def open_session(uri: str) -> Any:
    """Connect as transfers, the viewer and the panel fallback do."""
    driver = VFSSessionCache.get_or_connect(uri)
    assert driver is not None, VFSSessionCache.last_error
    return driver


def open_panel(uri: str) -> Any:
    """Connect as a panel does when it lists a folder."""
    return VFSManager.get_instance().get_fs(uri)[0]


both_routes = pytest.mark.parametrize("open_uri", [open_session, open_panel], ids=["session", "panel"])
every_protocol = pytest.mark.parametrize("scheme", list(USED))
# These read their options for as long as they are connected, not only while connecting.
live_protocols = pytest.mark.parametrize("scheme", ["ftp", "ftps", "webdav", "webdavs"])
tls_protocols = pytest.mark.parametrize("scheme", ["ftps", "webdavs"])


# ── the dialog's options are used ──────────────────────────────────────────

@both_routes
@every_protocol
def test_unsaved_connection_uses_the_options_in_the_dialog(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    open_uri(quick_connect(scheme, **CUSTOM))
    assert [c.options for c in network.opened] == [expected(scheme, CUSTOM)]


@pytest.mark.parametrize("user", ["alice@example.com", "DOMAIN\\alice", ""])
@both_routes
def test_options_are_found_whatever_the_user_name(
    network: Network, quick_connect: Callable[..., str], open_uri: Callable[[str], Any], user: str,
) -> None:
    open_uri(quick_connect("ftps", user=user, **CUSTOM))
    assert network.opened[0].options == expected("ftps", CUSTOM)


def test_archive_on_the_server_is_opened_with_the_same_options(quick_connect: Callable[..., str]) -> None:
    uri = quick_connect("webdavs", **CUSTOM)
    parsed = VFSManager.get_instance().parse_url(f"vfs://zip://::{uri.removeprefix('vfs://')}/a.zip")
    assert parsed["fs_kwargs"]["target_options"]["timeout"] == 42
    assert parsed["fs_kwargs"]["target_options"]["verify_ssl"] is False


# ── the server also has a saved connection ─────────────────────────────────

@pytest.mark.parametrize(("in_dialog", "in_store"), [(CUSTOM, DEFAULTS), (DEFAULTS, CUSTOM)],
                         ids=["custom-in-dialog", "custom-in-store"])
@both_routes
@every_protocol
def test_dialog_wins_over_the_saved_connection_without_changing_it(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
    in_dialog: dict[str, Any], in_store: dict[str, Any],
) -> None:
    save(scheme, **in_store)
    open_uri(quick_connect(scheme, **in_dialog))
    assert network.opened[0].options == expected(scheme, in_dialog)
    (stored,) = ConnectionManager().list_connections()
    assert {name: getattr(stored, name) for name in in_store} == in_store


@tls_protocols
def test_quick_connect_never_stores_an_unticked_box(quick_connect: Callable[..., str], scheme: str) -> None:
    quick_connect(scheme, verify_ssl=False)
    assert ConnectionManager().list_connections() == []


def _open_from_menu(qtbot: QtBot, conn: ConnectionConfig) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window._skip_app_quit = True
    window._rebuild_saved_connections_menu()
    with patch.object(window.active_panel, "add_tab") as add_tab:
        next(a for a in window._saved_connections_menu.actions() if a.toolTip() == conn.uri).trigger()
    add_tab.assert_called_once_with(conn.uri)


def _open_from_drive_list(qtbot: QtBot, conn: ConnectionConfig) -> None:
    panel = MagicMock(spec=FilePanel, drive_combo=MagicMock())
    panel.drive_combo.itemData.return_value = conn.uri
    FilePanel._on_drive_combo_changed(panel, 1)
    panel.current_model().navigate_to.assert_called_once_with(conn.uri)


def _open_from_sidebar(qtbot: QtBot, conn: ConnectionConfig) -> None:
    _, (item,) = collect_locations_and_network(platform_name="darwin", partitions=[], connections=[conn])
    tab = MagicMock(spec=FilePanelTab, model=MagicMock())
    FilePanelTab._on_sidebar_item_selected(tab, item)
    tab.model.navigate_to.assert_called_once_with(conn.uri)


def _open_from_manager(qtbot: QtBot, conn: ConnectionConfig) -> None:
    dlg = ConnectionManagerDialog()
    qtbot.addWidget(dlg)
    dlg._edit.load(conn)
    with patch.object(dlg, "_save_current_config", return_value=True):
        dlg._on_connect()
    assert dlg.connect_uri == conn.uri


@pytest.mark.parametrize(
    "open_saved", [_open_from_menu, _open_from_drive_list, _open_from_sidebar, _open_from_manager],
)
def test_opening_the_saved_connection_returns_to_its_options(
    qtbot: QtBot, network: Network, quick_connect: Callable[..., str],
    open_saved: Callable[[QtBot, ConnectionConfig], None],
) -> None:
    conn = save("ftps", **DEFAULTS)
    held = open_session(quick_connect("ftps", **CUSTOM))
    open_saved(qtbot, conn)
    assert open_session(conn.uri) is not held
    assert network.opened[-1].options == expected("ftps", DEFAULTS)


# ── certificate checks are only skipped where the box was unticked ─────────

@pytest.mark.parametrize("other", [{"host": "other.example.com"}, {"port": 4443}, {"user": "bob"}],
                         ids=["host", "port", "user"])
@both_routes
@tls_protocols
def test_unticked_box_does_not_affect_other_servers(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
    other: dict[str, Any],
) -> None:
    open_uri(quick_connect(scheme, verify_ssl=False))
    open_uri(uri_for(scheme, **other))
    assert [c.options["verify_ssl"] for c in network.opened] == [False, True]


@both_routes
def test_box_unticked_for_another_protocol_is_ignored(
    network: Network, quick_connect: Callable[..., str], open_uri: Callable[[str], Any],
) -> None:
    """WebDAV on port 443 uses TLS, but the dialog greys the box out, still unticked."""
    open_uri(quick_connect("webdav", port=443, verify_ssl=False))
    assert network.opened[0].options["verify_ssl"] is True


@pytest.mark.parametrize("by_key", [False, True], ids=["disconnect", "disconnect_key"])
@both_routes
@tls_protocols
def test_disconnecting_forgets_the_options(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
    by_key: bool,
) -> None:
    uri = quick_connect(scheme, **CUSTOM)
    open_uri(uri)
    if by_key:
        VFSSessionCache.disconnect_key(VFSSessionCache.session_key(uri), uri)
    else:
        VFSSessionCache.disconnect(uri)
    open_uri(uri)
    assert [c.options["verify_ssl"] for c in network.opened] == [False, True]


@both_routes
@every_protocol
def test_automatic_reconnect_keeps_the_options(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    """A panel drops a stale connection and retries; the user did not end the session."""
    uri = quick_connect(scheme, **CUSTOM)
    open_uri(uri)
    VFSManager.get_instance().remove_from_cache(uri)
    network.opened.clear()
    WebDAVFileSystem.clear_instance_cache()
    from atbcmder.vfs.sftp_fsspec import ATBSFTPFileSystem
    ATBSFTPFileSystem.clear_instance_cache()
    open_uri(uri)
    assert [c.options for c in network.opened] == [expected(scheme, CUSTOM)]


# ── a session for the server is already open ───────────────────────────────

@both_routes
@live_protocols
def test_changed_options_open_a_new_connection_and_leave_the_old_one_running(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    held = open_uri(quick_connect(scheme, **CUSTOM))  # as a running copy holds it
    assert open_uri(quick_connect(scheme, **DEFAULTS)) is not held
    assert [c.options for c in network.opened] == [expected(scheme, CUSTOM), expected(scheme, DEFAULTS)]
    assert not network.opened[0].closed


@both_routes
@live_protocols
def test_changed_options_replace_a_session_opened_from_the_saved_connection(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    conn = save(scheme, **CUSTOM)
    held = open_uri(conn.uri)
    assert open_uri(quick_connect(scheme, **DEFAULTS)) is not held
    assert network.opened[-1].options == expected(scheme, DEFAULTS)


@both_routes
@every_protocol
def test_unchanged_options_keep_the_open_connection(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    open_uri(quick_connect(scheme, **CUSTOM))
    open_uri(quick_connect(scheme, **CUSTOM))
    assert len(network.opened) == 1


@both_routes
@pytest.mark.parametrize("scheme", ["smb", "sftp"])
def test_new_timeout_leaves_a_connected_session_open(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    """The timeout only limits connecting, so there is no reason to unmount or log in again."""
    open_uri(quick_connect(scheme, timeout=42))
    open_uri(quick_connect(scheme, timeout=7))
    assert len(network.opened) == 1
    assert not network.opened[0].closed


@both_routes
@live_protocols
def test_connection_started_with_the_old_options_is_not_reused(
    network: Network, quick_connect: Callable[..., str], scheme: str, open_uri: Callable[[str], Any],
) -> None:
    """The user changes the options while a slow connection attempt is still running."""
    uri = quick_connect(scheme, **CUSTOM)
    network.while_connecting = lambda: quick_connect(scheme, **DEFAULTS) and None
    open_uri(uri)
    open_uri(uri)
    assert [c.options for c in network.opened] == [expected(scheme, CUSTOM), expected(scheme, DEFAULTS)]


# ── the user name is only entered in the password prompt ───────────────────

@both_routes
def test_options_follow_the_user_name_entered_in_the_prompt(
    qtbot: QtBot, network: Network, open_uri: Callable[[str], Any],
) -> None:
    dlg = NetworkConnectionDialog()
    qtbot.addWidget(dlg)
    dlg.scheme_combo.setCurrentText("ftps")
    dlg.host_edit.setText(HOST)
    dlg.verify_ssl_cb.setChecked(False)
    dlg.timeout_spin.setValue(42)
    dlg.do_connect()

    prompt = SimpleNamespace(
        exec=lambda: True, password=lambda: "secret", username=lambda: "bob", save_password=lambda: False,
    )
    with patch("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog", return_value=prompt), \
         patch("atbcmder.ui.network_credentials_helper._safe_delete_later"):
        proceed, uri = resolve_or_prompt_network_credentials(None, dlg.result_url)
    assert proceed and "bob@" in uri

    open_uri(uri)
    open_uri(dlg.result_url)
    assert [(c.options["timeout"], c.options["verify_ssl"]) for c in network.opened][0] == (42, False)
    assert network.opened[1].options["verify_ssl"] is True  # moved to bob, not copied
