"""The password the user entered last must win over an older one from this session.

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

URI = "vfs://sftp://al@h:22/"
LABEL = "Server"

remember_or_not = pytest.mark.parametrize("remember", [False, True], ids=["unticked", "ticked"])


def _forget_session() -> None:
    """Drop everything that is only kept until the app quits."""
    VFSSessionCache.close_all()
    VFSSessionCache._temp_passwords.clear()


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

    def run(password: str, *, remember: bool = False, save_only: bool = False) -> NetworkConnectionDialog:
        dlg = NetworkConnectionDialog()
        qtbot.addWidget(dlg)
        dlg.scheme_combo.setCurrentText("sftp")
        dlg.label_edit.setText(LABEL)
        dlg.host_edit.setText("h")
        dlg.user_edit.setText("al")
        type_into(qtbot, dlg.pass_edit, password)
        dlg.remember_cb.setChecked(remember)
        (dlg.save_btn if save_only else dlg.connect_btn).click()
        return dlg

    return run


@pytest.fixture
def manager(qtbot: QtBot) -> Callable[[], ConnectionManagerDialog]:
    """Open Connection Manager with the saved connection selected."""

    def open_dialog() -> ConnectionManagerDialog:
        dlg = ConnectionManagerDialog()
        qtbot.addWidget(dlg)
        assert dlg._edit.label_edit.text() == LABEL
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


def driver_password(uri: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """The password a new network driver logs in with."""
    used: list[str] = []
    monkeypatch.setattr(
        "atbcmder.vfs.session_cache.create_driver", lambda url, **_kwargs: used.append(url.password),
    )
    VFSSessionCache.get_or_connect(uri)
    (password,) = used
    return password


def assert_logs_in_with(password: str, uri: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert panel_password(uri) == password
    assert driver_password(uri, monkeypatch) == password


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
    driver = SimpleNamespace(is_connected=True, _password="saved", close=lambda: None)
    VFSSessionCache._sessions[VFSSessionCache.session_key(URI)] = driver  # type: ignore[assignment]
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
