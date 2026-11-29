"""Issue #117: SFTP host keys must be verified (known_hosts + TOFU) before authentication."""

from __future__ import annotations

import base64
import socket
import threading
from pathlib import Path
from typing import Iterator

import fsspec
import paramiko
import pytest

import atbcmder.vfs.sftp_fsspec as sftp_fsspec
import atbcmder.vfs.sftp_vfs as sftp_vfs
from atbcmder.vfs.sftp_fsspec import ATBSFTPFileSystem
from atbcmder.vfs.vfs_manager import VFSManager


class _StubServer(paramiko.ServerInterface):
    def __init__(self) -> None:
        self.auth_attempts: list[str] = []

    def get_allowed_auths(self, username: str) -> str:
        return "password"

    def check_auth_password(self, username: str, password: str) -> int:
        self.auth_attempts.append(password)
        return paramiko.AUTH_SUCCESSFUL

    def check_channel_request(self, kind: str, chanid: int) -> int:
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED


class _SSHStub:
    """Minimal in-process SSH/SFTP server presenting a fixed host key."""

    def __init__(self) -> None:
        self.host_key = paramiko.RSAKey.generate(1024)
        self.server = _StubServer()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(4)
        self.port = self._sock.getsockname()[1]
        self._transports: list[paramiko.Transport] = []
        self._stop = False
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            t = paramiko.Transport(conn)
            t.add_server_key(self.host_key)
            t.set_subsystem_handler("sftp", paramiko.SFTPServer, paramiko.SFTPServerInterface)
            self._transports.append(t)
            try:
                t.start_server(server=self.server)
            except Exception:
                pass

    @property
    def known_hosts_name(self) -> str:
        return f"[127.0.0.1]:{self.port}"

    def close(self) -> None:
        self._stop = True
        self._sock.close()
        for t in self._transports:
            t.close()


@pytest.fixture
def stub() -> Iterator[_SSHStub]:
    s = _SSHStub()
    yield s
    s.close()


@pytest.fixture
def known_hosts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    kh = tmp_path / ".ssh" / "known_hosts"
    monkeypatch.setattr(sftp_vfs, "_known_hosts_path", lambda: str(kh))
    monkeypatch.setattr(sftp_fsspec, "_known_hosts_path", lambda: str(kh))
    return kh


def _connect(stub: _SSHStub) -> ATBSFTPFileSystem:
    return ATBSFTPFileSystem(
        "127.0.0.1", port=stub.port, username="alice", password="s3cret",
        timeout=5, look_for_keys=False, allow_agent=False, skip_instance_cache=True,
    )


def _write_known(kh: Path, name: str, key: paramiko.PKey) -> None:
    kh.parent.mkdir(parents=True, exist_ok=True)
    kh.write_text(f"{name} {key.get_name()} {base64.b64encode(key.asbytes()).decode()}\n")


def test_unknown_host_rejected_before_password_is_sent(stub: _SSHStub, known_hosts: Path) -> None:
    # Headless default callback rejects unknown hosts.
    with pytest.raises(Exception):
        _connect(stub)
    assert stub.server.auth_attempts == []
    assert not known_hosts.exists()


def test_known_host_key_connects(stub: _SSHStub, known_hosts: Path) -> None:
    _write_known(known_hosts, stub.known_hosts_name, stub.host_key)
    fs = _connect(stub)
    try:
        assert stub.server.auth_attempts == ["s3cret"]
        assert isinstance(fs.client.get_transport().get_remote_server_key(), paramiko.PKey)
    finally:
        fs.client.close()


def test_mismatched_host_key_hard_fails(stub: _SSHStub, known_hosts: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_known(known_hosts, stub.known_hosts_name, paramiko.RSAKey.generate(1024))
    # Even a callback that accepts everything must not override a mismatch.
    monkeypatch.setattr(sftp_fsspec, "get_ui_host_key_callback", lambda: (lambda *a: True))
    with pytest.raises(ConnectionError) as exc:
        _connect(stub)
    assert "127.0.0.1" in str(exc.value)
    assert stub.server.auth_attempts == []


def test_tofu_accept_persists_key(stub: _SSHStub, known_hosts: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, str, str]] = []

    def accept(host: str, fp: str, kt: str) -> bool:
        seen.append((host, fp, kt))
        return True

    monkeypatch.setattr(sftp_fsspec, "get_ui_host_key_callback", lambda: accept)
    fs = _connect(stub)
    fs.client.close()
    assert seen and seen[0][0] == stub.known_hosts_name and seen[0][1].startswith("SHA256:")
    assert stub.known_hosts_name in known_hosts.read_text()
    # Second connection is silent: callback not consulted again.
    seen.clear()
    fs = _connect(stub)
    fs.client.close()
    assert seen == []


def test_fsspec_registry_resolves_hardened_class() -> None:
    # Chained URLs (zip://::sftp://…) are instantiated by fsspec itself.
    assert fsspec.get_filesystem_class("sftp") is ATBSFTPFileSystem
    assert fsspec.get_filesystem_class("ssh") is ATBSFTPFileSystem


def test_vfs_manager_get_fs_uses_hardened_class(monkeypatch: pytest.MonkeyPatch) -> None:
    created: dict = {}

    class _Fake(ATBSFTPFileSystem):
        def __init__(self, host: str, **kw: object) -> None:  # noqa: D401 - no network
            created["host"] = host
            created["kw"] = kw

    monkeypatch.setattr("atbcmder.vfs.vfs_manager.ATBSFTPFileSystem", _Fake, raising=False)
    monkeypatch.setattr("atbcmder.vfs.sftp_fsspec.ATBSFTPFileSystem", _Fake)
    VFSManager.reset_instance()
    try:
        fs, path = VFSManager.get_instance().get_fs("vfs://sftp://alice@example.com:22/data")
        assert isinstance(fs, _Fake)
        assert created["host"] == "example.com"
        assert path == "/data"
    finally:
        VFSManager.reset_instance()


def test_get_fs_propagates_host_key_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **kw: object) -> None:
        raise ConnectionError("host key mismatch")

    monkeypatch.setattr("atbcmder.vfs.sftp_fsspec.ATBSFTPFileSystem", boom)
    VFSManager.reset_instance()
    try:
        with pytest.raises(ConnectionError):
            VFSManager.get_instance().get_fs("vfs://sftp://alice@example.com:22/data")
    finally:
        VFSManager.reset_instance()


def test_sftpvfs_connect_records_mismatch_error(stub: _SSHStub, known_hosts: Path) -> None:
    from atbcmder.vfs.base_network import parse_vfs_url

    _write_known(known_hosts, stub.known_hosts_name, paramiko.RSAKey.generate(1024))
    url = parse_vfs_url(f"vfs://sftp://alice@127.0.0.1:{stub.port}/")
    assert url is not None
    drv = sftp_vfs.SFTPVFS(url, password="s3cret", host_key_callback=lambda *a: True, timeout=5)
    assert drv.connect() is False
    assert "127.0.0.1" in drv.last_error and "known_hosts" in drv.last_error
    assert stub.server.auth_attempts == []


def test_mismatch_message_translated_in_all_locales() -> None:
    import gettext

    root = Path(sftp_fsspec.__file__).resolve().parents[1] / "locale"
    msgid = sftp_fsspec.HOST_KEY_MISMATCH_MSG
    mos = sorted(root.glob("*/LC_MESSAGES/atbcmder.mo"))
    assert len(mos) >= 31
    for mo in mos:
        with mo.open("rb") as fh:
            translated = gettext.GNUTranslations(fh).gettext(msgid)
        assert translated != msgid, mo
        for ph in ("{host}", "{key_type}", "{fp}"):
            assert ph in translated, (mo, ph)
        translated.format(host="h", key_type="k", fp="f")


def test_mismatch_message_is_in_the_template() -> None:
    from scripts.mine_translations import parse_po

    pot = Path(sftp_fsspec.__file__).resolve().parents[1] / "locale" / "atbcmder.pot"
    assert sftp_fsspec.HOST_KEY_MISMATCH_MSG in parse_po(pot)
