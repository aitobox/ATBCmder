"""SFTP Quick Connect with a private key asks for a secret only when the key needs one.

The dialog, the key files, the connection store and the session cache are real. Only the
password prompt is replaced, by one that records how it was opened. No test talks to the SSH
agent of the person running it.
"""

from __future__ import annotations

import base64
import socket
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import paramiko
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from pytestqt.qtbot import QtBot

from atbcmder.ui import network_credentials_helper
from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
from atbcmder.ui.network_password_dialog import NetworkPasswordDialog
from atbcmder.vfs import sftp_fsspec
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager

HOST = "files.example.com"
PASSPHRASE = "open sesame"


def _forget_session() -> None:
    """Drop everything that is only kept until the app quits."""
    VFSSessionCache.close_all()
    VFSSessionCache._temp_passwords.clear()
    VFSSessionCache._temp_private_keys.clear()


@pytest.fixture(autouse=True)
def clean_session(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)
    _forget_session()
    yield
    _forget_session()


class Prompt:
    """Stands in for the password prompt. The user cancels it unless *answer* is set."""

    def __init__(self) -> None:
        self.opened: list[dict[str, Any]] = []
        self.answer: str | None = None
        self.user: str | None = None

    def __call__(self, **kwargs: Any) -> Prompt:
        self.opened.append(kwargs)
        return self

    def exec(self) -> int:
        return int(self.answer is not None)

    def password(self) -> str:
        return self.answer or ""

    def username(self) -> str:
        return self.user if self.user is not None else self.opened[-1]["user"]

    def save_password(self) -> bool:
        return False


@pytest.fixture
def prompt(monkeypatch: pytest.MonkeyPatch) -> Prompt:
    fake = Prompt()
    monkeypatch.setattr(network_credentials_helper, "NetworkPasswordDialog", fake)
    monkeypatch.setattr(network_credentials_helper, "_safe_delete_later", lambda _dlg: None)
    return fake


@pytest.fixture
def quick_connect(qtbot: QtBot) -> Callable[..., str]:
    """Fill in the Quick Connect dialog, press Connect and return the address it opens."""

    def connect(private_key: str | Path, *, user: str = "alice", host: str = HOST, port: int = 22) -> str:
        dlg = NetworkConnectionDialog()
        qtbot.addWidget(dlg)
        dlg.scheme_combo.setCurrentText("sftp")
        dlg.host_edit.setText(host)
        dlg.port_edit.setText(str(port))
        dlg.user_edit.setText(user)
        dlg.key_edit.setText(str(private_key))
        dlg.connect_btn.click()
        assert dlg.result_url
        return dlg.result_url

    return connect


def write_key(path: Path, passphrase: str = "", *, pem: bool = False) -> Path:
    """Write a new key pair as ssh-keygen does, in the current format or the older PEM one."""
    key: Any = rsa.generate_private_key(65537, 2048) if pem else ed25519.Ed25519PrivateKey.generate()
    path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL if pem else serialization.PrivateFormat.OpenSSH,
        serialization.BestAvailableEncryption(passphrase.encode()) if passphrase else serialization.NoEncryption(),
    ))
    path.with_name(path.name + ".pub").write_bytes(key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH,
    ))
    return path


def public_blob(key_file: Path) -> bytes:
    return base64.b64decode(key_file.with_name(key_file.name + ".pub").read_text().split()[1])


def resolve(uri: str) -> tuple[bool, str]:
    """Look up the credentials as every panel does before it opens *uri*."""
    return network_credentials_helper.resolve_or_prompt_network_credentials(None, uri)


key_formats = pytest.mark.parametrize("pem", [False, True], ids=["openssh", "pem"])


# ── a key that works as it is ──────────────────────────────────────────────

@key_formats
def test_usable_key_does_not_ask_for_a_password(
    prompt: Prompt, quick_connect: Callable[..., str], tmp_path: Path, pem: bool,
) -> None:
    uri = quick_connect(write_key(tmp_path / "id_test", pem=pem))
    assert resolve(uri) == (True, uri)
    assert prompt.opened == []


def test_key_path_may_start_with_a_tilde(
    prompt: Prompt, quick_connect: Callable[..., str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The hint in the empty field shows such a path."""
    monkeypatch.setenv("HOME", str(tmp_path))
    key = write_key(tmp_path / "id_test")
    uri = quick_connect("~/id_test")
    assert resolve(uri) == (True, uri)
    assert prompt.opened == []
    assert VFSManager.get_instance().parse_url(uri)["fs_kwargs"]["key_filename"] == str(key)


@pytest.mark.parametrize("other", [f"bob@{HOST}:22", f"{HOST}:22", f"alice@{HOST}:2222", "alice@other.example.com:22"])
def test_key_is_only_used_for_the_server_and_user_it_was_typed_for(
    prompt: Prompt, quick_connect: Callable[..., str], tmp_path: Path, other: str,
) -> None:
    quick_connect(write_key(tmp_path / "id_test"))
    assert resolve(f"vfs://sftp://{other}/") == (False, "")
    assert len(prompt.opened) == 1


def test_file_that_is_no_key_is_left_to_the_connection_to_report(
    prompt: Prompt, quick_connect: Callable[..., str], tmp_path: Path,
) -> None:
    (tmp_path / "photo.jpg").write_bytes(b"\xff\xd8\xff\x00" * 50)
    uri = quick_connect(tmp_path / "photo.jpg")
    assert resolve(uri) == (True, uri)
    assert prompt.opened == []


# ── a key with a passphrase ────────────────────────────────────────────────

@pytest.fixture(params=["typed", "saved"])
def key_uri(request: pytest.FixtureRequest, quick_connect: Callable[..., str]) -> Callable[[Path], str]:
    """The address of a connection that logs in with a key, from Quick Connect or a saved one."""

    def make(key: Path) -> str:
        if request.param == "typed":
            return quick_connect(key)
        conn = ConnectionConfig(label="Build", scheme="sftp", host=HOST, user="alice", private_key=str(key))
        ConnectionManager().add_connection(conn)
        return conn.uri

    return make


@key_formats
def test_encrypted_key_asks_for_its_passphrase(
    prompt: Prompt, key_uri: Callable[[Path], str], tmp_path: Path, pem: bool,
) -> None:
    key = write_key(tmp_path / "id_test", PASSPHRASE, pem=pem)
    uri = key_uri(key)
    prompt.answer = PASSPHRASE
    assert resolve(uri) == (True, uri)
    assert [p["encrypted_key"] for p in prompt.opened] == [str(key)]

    login = VFSManager.get_instance().parse_url(uri)["fs_kwargs"]
    assert (login["key_filename"], login["password"]) == (str(key), PASSPHRASE)
    assert resolve(uri) == (True, uri)
    assert len(prompt.opened) == 1  # known until the app quits


def test_key_follows_the_user_name_changed_in_the_prompt(
    prompt: Prompt, key_uri: Callable[[Path], str], tmp_path: Path,
) -> None:
    key = write_key(tmp_path / "id_test", PASSPHRASE)
    uri = key_uri(key)
    prompt.answer, prompt.user = PASSPHRASE, "bob"
    proceed, target = resolve(uri)
    assert proceed and "bob@" in target
    assert VFSManager.get_instance().parse_url(target)["fs_kwargs"]["key_filename"] == str(key)


class FakeAgent:
    keys: list[bytes] = []

    def get_keys(self) -> list[Any]:
        class Key:
            def __init__(self, blob: bytes) -> None:
                self.asbytes = lambda: blob

        return [Key(blob) for blob in self.keys]

    def close(self) -> None:
        pass


@key_formats
def test_key_unlocked_in_the_ssh_agent_does_not_ask(
    prompt: Prompt, key_uri: Callable[[Path], str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pem: bool,
) -> None:
    key = write_key(tmp_path / "id_test", PASSPHRASE, pem=pem)
    monkeypatch.setattr(paramiko, "Agent", FakeAgent)
    monkeypatch.setattr(FakeAgent, "keys", [public_blob(key)])
    uri = key_uri(key)
    assert resolve(uri) == (True, uri)
    assert prompt.opened == []


def test_other_keys_in_the_ssh_agent_do_not_help(
    prompt: Prompt, key_uri: Callable[[Path], str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = write_key(tmp_path / "id_test", PASSPHRASE)
    monkeypatch.setattr(paramiko, "Agent", FakeAgent)
    monkeypatch.setattr(FakeAgent, "keys", [public_blob(write_key(tmp_path / "id_other"))])
    assert resolve(key_uri(key)) == (False, "")
    assert len(prompt.opened) == 1


def test_broken_ssh_agent_does_not_stop_the_prompt(
    prompt: Prompt, key_uri: Callable[[Path], str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> None:
        raise paramiko.SSHException("could not get keys from ssh-agent")

    monkeypatch.setattr(paramiko, "Agent", broken)
    assert resolve(key_uri(write_key(tmp_path / "id_test", PASSPHRASE))) == (False, "")
    assert len(prompt.opened) == 1


def test_passphrase_is_only_remembered_for_the_saved_connection_that_has_the_key(
    prompt: Prompt, quick_connect: Callable[..., str], tmp_path: Path,
) -> None:
    """Stored elsewhere it would become the login password of a connection without this key."""
    key = write_key(tmp_path / "id_test", PASSPHRASE)
    resolve(quick_connect(key))
    conn = ConnectionConfig(label="Build", scheme="sftp", host=HOST, user="alice")
    ConnectionManager().add_connection(conn)
    resolve(conn.uri)
    conn.private_key = str(key)
    ConnectionManager().update_connection("Build", conn)
    resolve(conn.uri)
    assert [p["can_remember"] for p in prompt.opened] == [False, False, True]


# ── a key file that does not exist ─────────────────────────────────────────

def test_missing_key_file_is_named_in_the_password_prompt(
    prompt: Prompt, key_uri: Callable[[Path], str], tmp_path: Path,
) -> None:
    assert resolve(key_uri(tmp_path / "gone")) == (False, "")
    assert [(p["missing_key"], p["encrypted_key"]) for p in prompt.opened] == [(str(tmp_path / "gone"), "")]


# ── what the prompt says ───────────────────────────────────────────────────

def test_prompt_asks_for_the_passphrase_of_the_key(qtbot: QtBot) -> None:
    dlg = NetworkPasswordDialog(scheme="sftp", host=HOST, encrypted_key="/keys/id_test", can_remember=False)
    qtbot.addWidget(dlg)
    for _ in range(2):
        assert "/keys/id_test" in dlg.subtitle_label.text()
        assert dlg.pass_label.text() == "Passphrase:"
        assert dlg.pass_edit.placeholderText() == "passphrase"
        dlg.retranslate_ui()
    assert dlg.remember_cb.isHidden()
    assert not dlg.save_password()


def test_prompt_names_the_missing_key_and_asks_for_the_password(qtbot: QtBot) -> None:
    dlg = NetworkPasswordDialog(scheme="sftp", host=HOST, missing_key="/keys/gone")
    qtbot.addWidget(dlg)
    for _ in range(2):
        assert "/keys/gone" in dlg.subtitle_label.text()
        assert dlg.pass_label.text() == "Password:"
        dlg.retranslate_ui()
    assert not dlg.remember_cb.isHidden()


# ── logging in to a real server ────────────────────────────────────────────

class _Server(paramiko.ServerInterface):
    """Accepts one public key, or the password "secret"."""

    def __init__(self, blob: bytes) -> None:
        self.blob = blob

    def get_allowed_auths(self, username: str) -> str:
        return "publickey,password"

    def check_auth_publickey(self, username: str, key: paramiko.PKey) -> int:
        return paramiko.AUTH_SUCCESSFUL if key.asbytes() == self.blob else paramiko.AUTH_FAILED

    def check_auth_password(self, username: str, password: str) -> int:
        return paramiko.AUTH_SUCCESSFUL if password == "secret" else paramiko.AUTH_FAILED

    def check_channel_request(self, kind: str, chanid: int) -> int:
        return paramiko.OPEN_SUCCEEDED


class _EmptyFolder(paramiko.SFTPServerInterface):
    def list_folder(self, path: str) -> list[paramiko.SFTPAttributes]:
        return []


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Callable[[bytes], int]]:
    """Start an SFTP server on this computer that knows one public key; return its port."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # no keys and known_hosts of the person testing
    monkeypatch.setattr(sftp_fsspec, "get_ui_host_key_callback", lambda: lambda *_args: True)
    open_things: list[Any] = []

    def start(blob: bytes) -> int:
        listener = socket.create_server(("127.0.0.1", 0))
        open_things.append(listener)

        def accept() -> None:
            conn, _ = listener.accept()
            transport = paramiko.Transport(conn)
            open_things.append(transport)
            transport.add_server_key(paramiko.RSAKey.generate(2048))
            transport.set_subsystem_handler("sftp", paramiko.SFTPServer, _EmptyFolder)
            transport.start_server(server=_Server(blob))

        threading.Thread(target=accept, daemon=True).start()
        return int(listener.getsockname()[1])

    yield start
    for thing in open_things:
        thing.close()


@pytest.mark.parametrize(
    "kind, answer", [("plain", None), ("encrypted", PASSPHRASE), ("missing", "secret")],
)
def test_panel_logs_in(
    prompt: Prompt, quick_connect: Callable[..., str], serve: Callable[[bytes], int], tmp_path: Path,
    kind: str, answer: str | None,
) -> None:
    key = write_key(tmp_path / "id_test", PASSPHRASE if kind == "encrypted" else "")
    port = serve(public_blob(key))
    if kind == "missing":
        key.unlink()
    prompt.answer = answer
    uri = quick_connect(key, host="127.0.0.1", port=port)
    assert resolve(uri) == (True, uri)
    assert len(prompt.opened) == (answer is not None)

    fs, path = VFSManager.get_instance().get_fs(uri)
    try:
        assert fs.ls(path) == []
    finally:
        fs.client.close()
        VFSManager.get_instance()._fs_cache.clear()
