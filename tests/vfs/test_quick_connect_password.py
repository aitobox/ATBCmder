"""Quick Connect must not ask again for the password typed in its dialog.

The dialog, the connection store and the session cache are real. Only the password prompt is
replaced, by one that counts how often it opens. ``tests/conftest.py`` fakes the keychain.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from atbcmder.ui import network_credentials_helper
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
from atbcmder.vfs.cloud_auth import CloudAuthManager
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from tests._platform import pretend_platform

HOST = "files.example.com"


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


@pytest.fixture
def prompts(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The password prompts that were opened. The user cancels each one."""
    opened: list[dict[str, Any]] = []

    class CancelledPrompt:
        def __init__(self, **kwargs: Any) -> None:
            opened.append(kwargs)

        def exec(self) -> int:
            return 0

    monkeypatch.setattr(network_credentials_helper, "NetworkPasswordDialog", CancelledPrompt)
    monkeypatch.setattr(network_credentials_helper, "_safe_delete_later", lambda _dlg: None)
    return opened


@pytest.fixture
def quick_connect(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> Callable[..., str]:
    """Fill in the Quick Connect dialog, press Connect and return the address it opens."""
    pretend_platform(monkeypatch, "darwin")  # the dialog offers SMB only on macOS

    def connect(
        scheme: str = "sftp", *, user: str = "alice", password: str = "secret", remember: bool = False,
        label: str = "", private_key: str = "", verify_ssl: bool = True,
    ) -> str:
        dlg = NetworkConnectionDialog()
        qtbot.addWidget(dlg)
        dlg.scheme_combo.setCurrentText(scheme)
        assert dlg.scheme_combo.currentText() == scheme
        dlg.label_edit.setText(label)
        dlg.host_edit.setText(HOST)
        dlg.user_edit.setText(user)
        dlg.pass_edit.setText(password)
        dlg.key_edit.setText(private_key)
        dlg.path_edit.setText("/share")
        dlg.remember_cb.setChecked(remember)
        dlg.verify_ssl_cb.setChecked(verify_ssl)
        dlg.connect_btn.click()
        assert dlg.result_url
        return dlg.result_url

    return connect


def open_uri(uri: str) -> bool:
    """Look up the credentials as every panel does before it opens *uri*."""
    proceed, _ = network_credentials_helper.resolve_or_prompt_network_credentials(None, uri)
    return proceed


def panel_password(uri: str) -> str:
    """The password a panel logs in with when it lists *uri*."""
    return VFSManager.get_instance().parse_url(uri)["password"]


remember_or_not = pytest.mark.parametrize("remember", [False, True], ids=["unticked", "ticked"])
# Each of these is written differently in an address, except the first.
user_names = pytest.mark.parametrize("user", ["alice", "a@b.com", "DOMAIN\\alice", "50%off", "a%40b.com", "ünal:x/y"])


# ── the typed password is used ─────────────────────────────────────────────

@remember_or_not
@user_names
@pytest.mark.parametrize("scheme", ["smb", "sftp", "ftp", "ftps", "webdav", "webdavs"])
def test_typed_password_is_used_without_asking_again(
    prompts: list, quick_connect: Callable[..., str], scheme: str, user: str, remember: bool,
) -> None:
    uri = quick_connect(scheme, user=user, remember=remember)
    assert open_uri(uri)
    assert prompts == []
    assert panel_password(uri) == "secret"


@remember_or_not
def test_typed_password_replaces_an_older_one_of_this_session(
    prompts: list, quick_connect: Callable[..., str], remember: bool,
) -> None:
    quick_connect(password="mistyped")
    assert panel_password(quick_connect(password="secret", remember=remember)) == "secret"


@user_names
def test_typed_private_key_is_used(quick_connect: Callable[..., str], user: str) -> None:
    uri = quick_connect(user=user, private_key="/keys/id_ed25519")
    assert VFSManager.get_instance().parse_url(uri)["fs_kwargs"]["key_filename"] == "/keys/id_ed25519"


@pytest.mark.parametrize("userinfo", ["", "bob@", "a%2540b.com@", "a@"])
def test_other_accounts_never_receive_the_password(
    prompts: list, quick_connect: Callable[..., str], userinfo: str,
) -> None:
    quick_connect(user="a@b.com", private_key="/keys/id_ed25519")
    other = f"vfs://sftp://{userinfo}{HOST}:22/share"
    assert not open_uri(other)
    assert len(prompts) == 1
    parsed = VFSManager.get_instance().parse_url(other)
    assert parsed["password"] == ""
    assert "key_filename" not in parsed["fs_kwargs"]


# ── "Remember password" keeps its promise ──────────────────────────────────

@user_names
def test_ticked_box_stores_the_password_in_the_keychain(
    prompts: list, quick_connect: Callable[..., str], user: str,
) -> None:
    uri = quick_connect(user=user, remember=True)
    (conn,) = ConnectionManager().list_connections()
    assert conn.uri == uri
    assert conn.label == f"{user}@{HOST}"
    assert ConnectionManager().get_password(conn.label) == "secret"

    _forget_session()  # as after a restart
    assert open_uri(uri)
    assert prompts == []
    assert panel_password(uri) == "secret"


def test_unticked_box_stores_nothing(quick_connect: Callable[..., str], _isolate_llm_keyring: Any) -> None:
    quick_connect()
    assert ConnectionManager().list_connections() == []
    assert _isolate_llm_keyring._store == {}


def test_remembered_connection_keeps_the_label_and_the_key_it_logs_in_with(
    quick_connect: Callable[..., str],
) -> None:
    quick_connect(remember=True, label="Build server", private_key="/keys/id_ed25519")
    (conn,) = ConnectionManager().list_connections()
    assert (conn.label, conn.private_key) == ("Build server", "/keys/id_ed25519")


def test_remembering_the_password_does_not_remember_to_skip_certificate_checks(
    quick_connect: Callable[..., str],
) -> None:
    quick_connect("ftps", remember=True, verify_ssl=False)
    (conn,) = ConnectionManager().list_connections()
    assert conn.verify_ssl is True


def test_saved_connection_only_gets_the_new_password(quick_connect: Callable[..., str]) -> None:
    saved = ConnectionConfig(
        label="Build server", scheme="sftp", host=HOST, user="alice", password="old", save_password=True,
        remote_path="/srv", timeout=77, private_key="/keys/id_rsa",
    )
    ConnectionManager().add_connection(saved)
    quick_connect(remember=True, label="Other label")

    (conn,) = ConnectionManager().list_connections()
    kept = ("label", "remote_path", "timeout", "private_key")
    assert [getattr(conn, name) for name in kept] == [getattr(saved, name) for name in kept]
    assert ConnectionManager().get_password("Build server") == "secret"


def test_label_of_another_server_is_not_overwritten(quick_connect: Callable[..., str]) -> None:
    other = ConnectionConfig(
        label="NAS", scheme="sftp", host="other.example.com", user="alice", password="other", save_password=True,
    )
    ConnectionManager().add_connection(other)
    quick_connect(remember=True, label="NAS")

    cm = ConnectionManager()
    assert [(c.label, c.host) for c in cm.list_connections()] == [("NAS", other.host), ("NAS (2)", HOST)]
    assert (cm.get_password("NAS"), cm.get_password("NAS (2)")) == ("other", "secret")


def test_ticked_box_without_a_password_stores_nothing(
    prompts: list, quick_connect: Callable[..., str],
) -> None:
    uri = quick_connect(password="", remember=True)
    assert ConnectionManager().list_connections() == []
    assert not open_uri(uri)
    assert len(prompts) == 1


def test_box_left_ticked_is_ignored_for_a_cloud_account(
    quick_connect: Callable[..., str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The dialog hides the box and the password there; the account signs in with a token."""
    monkeypatch.setattr(CloudAuthManager, "load_tokens", lambda *_args: {"refresh_token": "t"})
    quick_connect("gdrive", user="a@b.com", remember=True)
    assert ConnectionManager().list_connections() == []


def test_locked_keychain_is_reported_and_the_password_still_used(
    prompts: list, quick_connect: Callable[..., str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_args: str) -> None:
        raise RuntimeError("keychain is locked")

    shown: list[str] = []
    monkeypatch.setattr("keyring.set_password", refuse)
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, text: shown.append(text))

    uri = quick_connect(remember=True)
    assert len(shown) == 1 and "keychain is locked" in shown[0]
    assert open_uri(uri)
    assert prompts == []
    assert panel_password(uri) == "secret"
