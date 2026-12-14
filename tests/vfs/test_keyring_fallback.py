"""Linux sessions without a keyring keep secrets in memory instead of failing (#424)."""

from __future__ import annotations

import pytest
from keyring.errors import KeyringLocked, NoKeyringError

from atbcmder.vfs import cloud_auth, connection_manager
from atbcmder.vfs.cloud_auth import CloudAuthManager
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager, CredentialStoreError


class _NoBackend:
    """Behaves like keyring's ``fail.Keyring`` backend on a desktop without Secret Service."""

    calls = 0

    def get_password(self, service: str, user: str):
        type(self).calls += 1
        raise NoKeyringError("No recommended backend was available.")

    def set_password(self, service: str, user: str, value: str) -> None:
        type(self).calls += 1
        raise NoKeyringError("No recommended backend was available.")

    def delete_password(self, service: str, user: str) -> None:
        type(self).calls += 1
        raise NoKeyringError("No recommended backend was available.")


class _Locked(_NoBackend):
    def get_password(self, service: str, user: str):
        raise KeyringLocked("locked")


@pytest.fixture
def no_keyring(monkeypatch: pytest.MonkeyPatch) -> _NoBackend:
    monkeypatch.setattr("sys.platform", "linux")
    backend = _NoBackend()
    _NoBackend.calls = 0
    monkeypatch.setattr(connection_manager, "_keyring", lambda: backend)
    monkeypatch.setattr(cloud_auth, "keyring", backend)
    monkeypatch.setattr(cloud_auth, "HAS_KEYRING", True)
    CloudAuthManager.reset_cache()
    yield backend
    CloudAuthManager.reset_cache()


def test_connection_password_kept_for_the_session(no_keyring, caplog) -> None:
    mgr = ConnectionManager()
    conn = ConnectionConfig(label="nas", scheme="sftp", host="nas.local", user="me", password="s3cret")
    conn.save_password = True
    assert mgr.add_connection(conn)
    assert mgr.passwords_are_session_only
    assert mgr.get_password("nas") == "s3cret"
    warnings = [r for r in caplog.records if "session only" in r.getMessage()]
    assert len(warnings) == 1


def test_session_mode_stops_probing_the_keyring(no_keyring) -> None:
    mgr = ConnectionManager()
    conn = ConnectionConfig(label="nas", scheme="sftp", host="nas.local", password="x", save_password=True)
    mgr.add_connection(conn)
    calls = _NoBackend.calls
    mgr.get_password("nas")
    mgr.get_password("missing")
    assert _NoBackend.calls == calls


def test_locked_keychain_still_refuses_to_overwrite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(connection_manager, "_keyring", lambda: _Locked())
    mgr = ConnectionManager()
    conn = ConnectionConfig(label="nas", scheme="sftp", host="h", password="x", save_password=True)
    with pytest.raises(CredentialStoreError):
        mgr.add_connection(conn)
    assert not mgr.passwords_are_session_only


def test_macos_never_falls_back_to_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(connection_manager, "_keyring", lambda: _NoBackend())
    mgr = ConnectionManager()
    conn = ConnectionConfig(label="nas", scheme="sftp", host="h", password="x", save_password=True)
    with pytest.raises(CredentialStoreError):
        mgr.add_connection(conn)


def test_cloud_token_kept_for_the_session(no_keyring) -> None:
    auth = CloudAuthManager()
    auth.save_tokens("gdrive", "Me@Example.com", "refresh-1")
    assert auth.load_tokens("gdrive", "me@example.com") == "refresh-1"
    auth.clear_tokens("gdrive", "me@example.com")
    assert auth.load_tokens("gdrive", "me@example.com") is None
