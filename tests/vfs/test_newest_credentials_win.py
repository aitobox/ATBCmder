"""The password and private key the user entered last must win over older ones.

Older ones come from this session, or from another saved connection for the same account.

The dialogs, the connection store and the session cache are real; only the network driver is
replaced. ``tests/conftest.py`` fakes the keychain.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtWidgets import QLineEdit, QMessageBox
from pytestqt.qtbot import QtBot

from atbcmder.ui import network_credentials_helper
from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from tests._platform import pretend_platform

URI = "vfs://sftp://al@h:22/"
LABEL = "Server"

remember_or_not = pytest.mark.parametrize("remember", [False, True], ids=["unticked", "ticked"])


def _forget_session() -> None:
    """Drop everything that is only kept until the app quits."""
    VFSSessionCache.close_all()
    VFSSessionCache._temp_passwords.clear()
    VFSSessionCache._temp_private_keys.clear()


@pytest.fixture(autouse=True)
def clean_session() -> Iterator[None]:
    _forget_session()
    yield
    _forget_session()


@pytest.fixture(autouse=True)
def no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(**_kwargs: Any) -> None:
        pytest.fail("asked for a password that is already known")

    monkeypatch.setattr(network_credentials_helper, "NetworkPasswordDialog", fail)


@pytest.fixture
def saved() -> ConnectionConfig:
    """A saved connection for the server, with "saved" in the keychain."""
    conn = ConnectionConfig(
        label=LABEL, scheme="sftp", host="h", user="al", password="saved", save_password=True,
    )
    ConnectionManager().add_connection(conn)
    return conn


@pytest.fixture
def quick_connect(qtbot: QtBot) -> Callable[..., NetworkConnectionDialog]:
    """Fill in the Quick Connect dialog, press Connect or Save Connection, and return it."""

    def run(
        password: str, *, key: str = "", label: str = LABEL, remember: bool = False, save_only: bool = False,
    ) -> NetworkConnectionDialog:
        dlg = NetworkConnectionDialog()
        qtbot.addWidget(dlg)
        dlg.scheme_combo.setCurrentText("sftp")
        dlg.label_edit.setText(label)
        dlg.host_edit.setText("h")
        dlg.user_edit.setText("al")
        type_into(qtbot, dlg.pass_edit, password)
        dlg.key_edit.setText(key)
        dlg.remember_cb.setChecked(remember)
        (dlg.save_btn if save_only else dlg.connect_btn).click()
        return dlg

    return run


@pytest.fixture
def manager(qtbot: QtBot) -> Callable[..., ConnectionManagerDialog]:
    """Open Connection Manager with a saved connection selected."""

    def open_dialog(label: str = LABEL) -> ConnectionManagerDialog:
        dlg = ConnectionManagerDialog()
        qtbot.addWidget(dlg)
        dlg._populate_list(select_label=label)
        assert dlg._edit.label_edit.text() == label
        return dlg

    return open_dialog


def type_into(qtbot: QtBot, edit: QLineEdit, text: str) -> None:
    """Replace the text of *edit* with the keyboard, as the user does."""
    edit.selectAll()
    qtbot.keyClicks(edit, text)
    assert edit.text() == text


def panel_password(uri: str) -> str:
    """The password a panel logs in with, looked up as the Saved Connections menu does."""
    proceed, target = network_credentials_helper.resolve_or_prompt_network_credentials(None, uri)
    assert proceed
    return VFSManager.get_instance().parse_url(target)["password"]


def panel_key(uri: str) -> str:
    """The private key a panel logs in with."""
    return VFSManager.get_instance().parse_url(uri)["fs_kwargs"].get("key_filename", "")


def driver_login(uri: str, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    """The password and private key a new network driver logs in with."""
    used: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "atbcmder.vfs.session_cache.create_driver",
        lambda url, **kwargs: used.append((url.password, kwargs.get("private_key", ""))),
    )
    VFSSessionCache.get_or_connect(uri)
    (login,) = used
    return login


def assert_logs_in_with(password: str, uri: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert panel_password(uri) == password
    assert driver_login(uri, monkeypatch)[0] == password


def assert_uses_key(key: str, uri: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert panel_key(uri) == key
    assert driver_login(uri, monkeypatch)[1] == key


def save(label: str, password: str = "", **fields: Any) -> ConnectionConfig:
    """Store a connection as it is, without updating the others for the same account."""
    settings: dict[str, Any] = {"scheme": "sftp", "host": "h", "user": "al", "save_password": bool(password)}
    conn = ConnectionConfig(label=label, password=password, **{**settings, **fields})
    ConnectionManager().add_connection(conn, password_is_new=False)
    return conn


def stored_passwords() -> dict[str, str]:
    cm = ConnectionManager()
    return {conn.label: cm.get_password(conn.label) for conn in cm.list_connections()}


def open_session(**credentials: str) -> None:
    """Pretend that a connection to the server is open, logged in with *credentials*."""
    driver = SimpleNamespace(is_connected=True, close=lambda: None, **credentials)
    VFSSessionCache._sessions[VFSSessionCache.session_key(URI)] = driver  # type: ignore[assignment]


# ── connecting ─────────────────────────────────────────────────────────────

@remember_or_not
def test_connection_manager_connect_uses_the_new_password(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig,
    quick_connect: Callable, manager: Callable, remember: bool,
) -> None:
    quick_connect("old")
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._edit.remember_cb.setChecked(remember)
    dlg._btn_connect.click()

    assert ConnectionManager().get_password(LABEL) == ("new" if remember else "")
    assert_logs_in_with("new", dlg.connect_uri, monkeypatch)


def test_connect_uses_the_password_in_the_form_even_if_it_was_not_edited(
    monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig, quick_connect: Callable, manager: Callable,
) -> None:
    quick_connect("mistyped")
    dlg = manager()
    assert dlg._edit.pass_edit.text() == "saved"
    dlg._btn_connect.click()
    assert_logs_in_with("saved", dlg.connect_uri, monkeypatch)


def test_connect_uses_the_new_password_when_the_keychain_refuses_it(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig,
    quick_connect: Callable, manager: Callable,
) -> None:
    def refuse(*_args: str) -> None:
        raise RuntimeError("keychain is locked")

    quick_connect("old")
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "new")
    monkeypatch.setattr("keyring.set_password", refuse)
    dlg._btn_connect.click()
    assert_logs_in_with("new", dlg.connect_uri, monkeypatch)


# ── saving, then opening the connection from the Saved Connections menu ────

@remember_or_not
def test_connection_manager_save_replaces_the_old_password(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig,
    quick_connect: Callable, manager: Callable, remember: bool,
) -> None:
    quick_connect("old")
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._edit.remember_cb.setChecked(remember)
    dlg._btn_save.click()

    (conn,) = ConnectionManager().list_connections()
    assert_logs_in_with("new", conn.uri, monkeypatch)


@remember_or_not
def test_quick_connect_save_replaces_the_old_password(
    monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig, quick_connect: Callable, remember: bool,
) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    quick_connect("old")
    quick_connect("new", remember=remember, save_only=True)

    (conn,) = ConnectionManager().list_connections()
    assert_logs_in_with("new", conn.uri, monkeypatch)


def test_declining_to_overwrite_keeps_the_password_of_this_session(
    monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig, quick_connect: Callable,
) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    quick_connect("old")
    quick_connect("new", remember=True, save_only=True)
    assert panel_password(URI) == "old"


def test_saved_password_replaces_that_of_an_open_connection(
    qtbot: QtBot, saved: ConnectionConfig, manager: Callable,
) -> None:
    """The open connection logged in with the keychain password, so no typed one is known."""
    open_session(_password="saved")
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._btn_save.click()
    assert panel_password(URI) == "new"


def test_retyping_the_saved_password_replaces_a_mistyped_one(
    qtbot: QtBot, saved: ConnectionConfig, quick_connect: Callable, manager: Callable,
) -> None:
    quick_connect("mistyped")
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "saved")
    dlg._btn_save.click()
    assert panel_password(URI) == "saved"


def test_saving_another_setting_keeps_the_newer_password_of_this_session(
    saved: ConnectionConfig, quick_connect: Callable, manager: Callable,
) -> None:
    quick_connect("typed later")
    dlg = manager()
    dlg._edit.timeout_spin.setValue(77)
    dlg._btn_save.click()
    assert ConnectionManager().list_connections()[0].timeout == 77
    assert panel_password(URI) == "typed later"


def test_pointing_a_saved_connection_at_another_server_replaces_the_password_there(
    saved: ConnectionConfig, manager: Callable,
) -> None:
    other = "vfs://sftp://al@h2:22/"
    VFSSessionCache.register_temp_password(other, "old")
    dlg = manager()
    dlg._edit.host_edit.setText("h2")
    dlg._btn_save.click()
    assert panel_password(other) == "saved"


def test_saving_alone_keeps_no_extra_copy_of_the_password_in_memory(
    qtbot: QtBot, saved: ConnectionConfig, quick_connect: Callable, manager: Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._btn_save.click()
    quick_connect("newer", remember=True, save_only=True)
    assert VFSSessionCache.iter_temp_password_items() == []
    assert panel_password(URI) == "newer"


# ── who else is affected ───────────────────────────────────────────────────

def test_other_accounts_keep_their_own_password(
    qtbot: QtBot, saved: ConnectionConfig, quick_connect: Callable, manager: Callable,
) -> None:
    others = {
        "vfs://sftp://h:22/": "",
        "vfs://sftp://bob@h:22/": "bob's",
        "vfs://sftp://al@h:2222/": "other port",
        "vfs://ftp://al@h:22/": "other protocol",
    }
    for uri, password in others.items():
        if password:
            VFSSessionCache.register_temp_password(uri, password)
    quick_connect("old")
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._btn_connect.click()
    parse = VFSManager.get_instance().parse_url
    assert {uri: parse(uri)["password"] for uri in others} == others


def test_new_password_counts_for_every_share_of_an_smb_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """An SMB account has one password, however many shares were opened with the old one."""
    share_a, share_b = "vfs://smb://al@h/a", "vfs://smb://al@h/b"
    VFSSessionCache.register_temp_password(share_a, "old")
    VFSSessionCache.register_temp_password("vfs://smb://bob@h/a", "bob's")
    VFSSessionCache.register_temp_password(share_b, "new")
    for uri in (share_a, share_b):
        assert_logs_in_with("new", uri, monkeypatch)
    assert panel_password("vfs://smb://bob@h/a") == "bob's"


# ── several saved connections for one account ──────────────────────────────

@pytest.mark.parametrize("button", ["_btn_save", "_btn_connect"])
@pytest.mark.parametrize("scheme", ["sftp", "smb"])
def test_new_password_is_stored_for_every_connection_of_the_account(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, manager: Callable, scheme: str, button: str,
) -> None:
    pretend_platform(monkeypatch, "darwin")  # the dialog offers SMB only on macOS
    first = save("First", "old", scheme=scheme, remote_path="/a")
    second = save("Second", "old", scheme=scheme, remote_path="/b")
    dlg = manager("Second")
    type_into(qtbot, dlg._edit.pass_edit, "new")
    getattr(dlg, button).click()

    assert stored_passwords() == {"First": "new", "Second": "new"}
    _forget_session()  # as after a restart
    for conn in (first, second):
        assert_logs_in_with("new", conn.uri, monkeypatch)


def test_new_password_saved_in_quick_connect_is_stored_for_every_connection(
    monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig, quick_connect: Callable,
) -> None:
    quick_connect("new", label="Other", remember=True, save_only=True)
    assert stored_passwords() == {LABEL: "new", "Other": "new"}
    assert_logs_in_with("new", saved.uri, monkeypatch)


def test_password_stored_only_in_a_later_connection_is_used(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, manager: Callable,
) -> None:
    """The first connection does not remember its password, and that stays so."""
    save("First", save_password=False)
    save("Second", "old")
    dlg = manager("Second")
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._btn_save.click()
    assert stored_passwords() == {"First": "", "Second": "new"}
    assert_logs_in_with("new", URI, monkeypatch)


def test_other_accounts_keep_their_stored_password(
    qtbot: QtBot, saved: ConnectionConfig, manager: Callable,
) -> None:
    save("No user", "1", user="")
    save("Other user", "2", user="bob")
    save("Other port", "3", port=2222)
    save("Other protocol", "4", scheme="ftp", port=22)
    save("Other host", "5", host="h2")
    before = stored_passwords()
    dlg = manager()
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._btn_save.click()
    assert stored_passwords() == {**before, LABEL: "new"}


def test_passphrase_of_another_key_is_not_replaced(qtbot: QtBot, manager: Callable) -> None:
    """With an encrypted SFTP key, the password field holds the passphrase of that key."""
    save("Key A", "passphrase A", private_key="/a")
    save("Key B", "passphrase B", private_key="/b")
    save("Key B too", "passphrase B", private_key="/b")
    save("No key", "password")
    dlg = manager("Key B")
    type_into(qtbot, dlg._edit.pass_edit, "new B")
    dlg._btn_save.click()
    dlg._populate_list(select_label="No key")
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._btn_save.click()
    assert stored_passwords() == {
        "Key A": "passphrase A", "Key B": "new B", "Key B too": "new B", "No key": "new",
    }


def test_passphrase_of_another_key_is_not_sent_as_the_password(monkeypatch: pytest.MonkeyPatch) -> None:
    save("Key A", private_key="/a")
    save("Key B", "passphrase B", private_key="/b")
    assert driver_login(URI, monkeypatch) == ("", "/a")
    save("No key", "password")
    assert driver_login(URI, monkeypatch) == ("password", "/a")


def test_outdated_password_that_was_not_typed_replaces_nothing(manager: Callable) -> None:
    """Passwords may differ since before they were kept the same: which is right is unknown."""
    save("First", "outdated")
    save("Second", "right")
    dlg = manager("First")
    dlg._edit.timeout_spin.setValue(77)
    dlg._btn_save.click()
    dlg._btn_dup.click()
    assert stored_passwords() == {"First": "outdated", "Second": "right", "First (copy)": "outdated"}


def test_retyping_the_right_password_repairs_the_other_connections(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, manager: Callable,
) -> None:
    save("First", "outdated")
    save("Second", "right")
    dlg = manager("Second")
    type_into(qtbot, dlg._edit.pass_edit, "right")
    dlg._btn_save.click()
    assert stored_passwords() == {"First": "right", "Second": "right"}
    assert_logs_in_with("right", URI, monkeypatch)


def test_password_typed_first_and_remembered_later_is_stored_for_every_connection(
    qtbot: QtBot, saved: ConnectionConfig, manager: Callable,
) -> None:
    save("Second", save_password=False)
    dlg = manager("Second")
    type_into(qtbot, dlg._edit.pass_edit, "new")
    dlg._btn_save.click()
    assert stored_passwords() == {LABEL: "saved", "Second": ""}
    dlg._edit.remember_cb.setChecked(True)
    dlg._btn_save.click()
    assert stored_passwords() == {LABEL: "new", "Second": "new"}


def test_copy_of_an_updated_connection_has_the_new_password(qtbot: QtBot, manager: Callable) -> None:
    save("First", "old")
    save("Second", "old")
    dlg = manager("First")
    for label, password in (("First", "newer"), ("Second", "newest")):
        dlg._populate_list(select_label=label)
        type_into(qtbot, dlg._edit.pass_edit, password)
        dlg._btn_save.click()
    dlg._populate_list(select_label="First")
    dlg._btn_dup.click()
    assert stored_passwords() == {"First": "newest", "Second": "newest", "First (copy)": "newest"}


def test_other_secrets_of_the_updated_connections_are_kept() -> None:
    save("First", "old", custom_client_id="id", custom_client_secret="secret")
    ConnectionManager().add_connection(ConnectionConfig(
        label="Second", scheme="sftp", host="h", user="al", password="new", save_password=True,
    ))
    assert stored_passwords() == {"First": "new", "Second": "new"}
    assert ConnectionManager().get_client_credentials("First") == ("id", "secret")


# ── private keys ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("button", ["_btn_save", "_btn_connect"])
@pytest.mark.parametrize("key", ["/new", ""], ids=["changed", "cleared"])
@pytest.mark.parametrize("source", ["typed", "open connection"])
def test_connection_manager_replaces_the_old_key(
    monkeypatch: pytest.MonkeyPatch, quick_connect: Callable, manager: Callable,
    source: str, key: str, button: str,
) -> None:
    save(LABEL, "saved", private_key="/old")
    if source == "typed":
        quick_connect("saved", key="/old")
    else:
        open_session(_private_key="/old")
    dlg = manager()
    dlg._edit.key_edit.setText(key)  # as the Browse button does
    getattr(dlg, button).click()

    assert panel_key(URI) == key
    VFSSessionCache.close_all()
    assert_uses_key(key, URI, monkeypatch)


@pytest.mark.parametrize("key", ["/new", ""], ids=["changed", "cleared"])
def test_quick_connect_save_replaces_the_old_key(
    monkeypatch: pytest.MonkeyPatch, quick_connect: Callable, key: str,
) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    save(LABEL, "saved", private_key="/old")
    quick_connect("saved", key="/old")
    quick_connect("saved", key=key, remember=True, save_only=True)
    assert_uses_key(key, URI, monkeypatch)


@pytest.mark.parametrize("dialog", ["Connection Manager", "Quick Connect"])
def test_new_credentials_are_used_when_the_keychain_refuses_the_password(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, quick_connect: Callable, manager: Callable, dialog: str,
) -> None:
    """The key is not kept in the keychain, so it was saved nevertheless."""
    def refuse(*_args: str) -> None:
        raise RuntimeError("keychain is locked")

    save(LABEL, "saved", private_key="/old")
    quick_connect("saved", key="/old")
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr("keyring.set_password", refuse)
    if dialog == "Quick Connect":
        quick_connect("new", key="/new", remember=True, save_only=True)
    else:
        dlg = manager()
        type_into(qtbot, dlg._edit.pass_edit, "new")
        dlg._edit.key_edit.setText("/new")
        dlg._btn_save.click()
    assert stored_passwords() == {LABEL: "saved"}
    assert ConnectionManager().list_connections()[0].private_key == "/new"
    assert_logs_in_with("new", URI, monkeypatch)
    assert_uses_key("/new", URI, monkeypatch)


def test_saving_another_setting_keeps_the_newer_key_of_this_session(
    monkeypatch: pytest.MonkeyPatch, quick_connect: Callable, manager: Callable,
) -> None:
    save(LABEL, "saved", private_key="/saved")
    quick_connect("saved", key="/typed-later")
    dlg = manager()
    dlg._edit.timeout_spin.setValue(77)
    dlg._btn_save.click()
    assert_uses_key("/typed-later", URI, monkeypatch)


def test_saving_a_connection_that_never_had_a_key_keeps_that_of_this_session(
    monkeypatch: pytest.MonkeyPatch, quick_connect: Callable,
) -> None:
    quick_connect("secret", key="/typed")
    quick_connect("secret", remember=True, save_only=True)
    assert_uses_key("/typed", URI, monkeypatch)


def test_clearing_a_key_leaves_that_of_another_connection_in_use(
    monkeypatch: pytest.MonkeyPatch, quick_connect: Callable, manager: Callable,
) -> None:
    save(LABEL, "saved", private_key="/cleared")
    save("Second", "saved", private_key="/kept")
    quick_connect("saved", key="/cleared")
    dlg = manager()
    dlg._edit.key_edit.clear()
    dlg._btn_save.click()
    assert_uses_key("/kept", URI, monkeypatch)


def test_other_accounts_never_receive_the_new_key(
    monkeypatch: pytest.MonkeyPatch, saved: ConnectionConfig, quick_connect: Callable, manager: Callable,
) -> None:
    quick_connect("saved", key="/old")
    dlg = manager()
    dlg._edit.key_edit.setText("/new")
    dlg._btn_save.click()
    for other in ("vfs://sftp://h:22/", "vfs://sftp://bob@h:22/", "vfs://sftp://al@h:2222/"):
        assert VFSManager.get_instance().parse_url(other)["password"] == ""
        assert panel_key(other) == ""
        assert driver_login(other, monkeypatch) == ("", "")
