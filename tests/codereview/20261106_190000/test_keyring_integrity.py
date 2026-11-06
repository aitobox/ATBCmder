"""Issue #119: a failed keyring read must never erase the saved credential blobs."""

from __future__ import annotations

import json
from typing import Optional

import pytest

from atbcmder.vfs import cloud_auth, connection_manager
from atbcmder.vfs.cloud_auth import CLOUD_TOKENS_KEY, CloudAuthManager
from atbcmder.vfs.connection_manager import (
    KEYRING_SERVICE,
    ConnectionConfig,
    ConnectionManager,
    CredentialStoreError,
)

PASSWORDS_KEY = "VFS_Passwords_JSON"


class FakeKeyring:
    """In-memory keyring whose reads / writes can be made to fail."""

    def __init__(self, store: Optional[dict[tuple[str, str], str]] = None) -> None:
        self.store = dict(store or {})
        self.fail_reads = 0
        self.fail_writes = False

    def get_password(self, service: str, user: str) -> Optional[str]:
        if self.fail_reads:
            self.fail_reads -= 1
            raise RuntimeError("keychain locked")
        return self.store.get((service, user))

    def set_password(self, service: str, user: str, value: str) -> None:
        if self.fail_writes:
            raise RuntimeError("write denied")
        self.store[(service, user)] = value

    def delete_password(self, service: str, user: str) -> None:
        if self.fail_writes:
            raise RuntimeError("write denied")
        self.store.pop((service, user), None)


@pytest.fixture
def manager(monkeypatch: pytest.MonkeyPatch) -> tuple[ConnectionManager, FakeKeyring]:
    fake = FakeKeyring({(KEYRING_SERVICE, PASSWORDS_KEY): json.dumps({"old": "secret"})})
    monkeypatch.setattr(connection_manager, "HAS_KEYRING", True)
    monkeypatch.setattr(connection_manager, "_keyring", lambda: fake)
    monkeypatch.setattr(ConnectionManager, "load", lambda self: None)
    monkeypatch.setattr(ConnectionManager, "save", lambda self: None)
    cm = ConnectionManager()
    cm._connections = [ConnectionConfig(label="old", scheme="sftp", host="h", save_password=True)]
    return cm, fake


def _new_conn() -> ConnectionConfig:
    return ConnectionConfig(label="new", scheme="sftp", host="h2", password="pw", save_password=True)


def _stored_passwords(fake: FakeKeyring) -> dict:
    return json.loads(fake.store[(KEYRING_SERVICE, PASSWORDS_KEY)])


def test_failed_read_blocks_overwrite_and_reports(manager) -> None:
    cm, fake = manager
    fake.fail_reads = 100
    assert cm.get_password("old") == ""
    with pytest.raises(CredentialStoreError):
        cm.add_connection(_new_conn())
    assert _stored_passwords(fake) == {"old": "secret"}
    # The connection metadata itself is still kept.
    assert cm.get_connection("new") is not None


def test_failed_read_then_recovery_merges(manager) -> None:
    cm, fake = manager
    fake.fail_reads = 1
    assert cm._load_all_passwords() == {}
    assert cm._passwords_cache is None
    cm.add_connection(_new_conn())  # re-reads successfully, then writes
    assert _stored_passwords(fake) == {"old": "secret", "new": "pw"}


def test_failed_read_blocks_delete(manager) -> None:
    cm, fake = manager
    fake.fail_reads = 100
    with pytest.raises(CredentialStoreError):
        cm.delete_connection("old")
    assert _stored_passwords(fake) == {"old": "secret"}


def test_corrupt_blob_is_not_overwritten(manager) -> None:
    cm, fake = manager
    fake.store[(KEYRING_SERVICE, PASSWORDS_KEY)] = "{not json"
    with pytest.raises(CredentialStoreError):
        cm.add_connection(_new_conn())
    assert fake.store[(KEYRING_SERVICE, PASSWORDS_KEY)] == "{not json"


def test_save_failure_is_reported(manager) -> None:
    cm, fake = manager
    fake.fail_writes = True
    with pytest.raises(CredentialStoreError, match="write denied"):
        cm.add_connection(_new_conn())


def test_missing_blob_is_a_successful_empty_read(manager) -> None:
    cm, fake = manager
    fake.store.clear()
    cm.add_connection(_new_conn())
    assert _stored_passwords(fake) == {"new": "pw"}


def test_client_credential_migration_deferred_on_failed_read(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeKeyring({(KEYRING_SERVICE, PASSWORDS_KEY): json.dumps({"old": "secret"})})
    fake.fail_reads = 100
    monkeypatch.setattr(connection_manager, "HAS_KEYRING", True)
    monkeypatch.setattr(connection_manager, "_keyring", lambda: fake)
    saved: list[bool] = []
    monkeypatch.setattr(ConnectionManager, "save", lambda self: saved.append(True))

    class Cfg:
        def load(self) -> None:
            pass

        def get_connections(self) -> list[dict]:
            return [{"label": "g", "scheme": "gdrive", "custom_client_id": "cid"}]

    monkeypatch.setattr(connection_manager, "VFSConfig", Cfg)
    ConnectionManager()
    assert saved == []  # plaintext stays in the XML until the keychain accepts it
    assert _stored_passwords(fake) == {"old": "secret"}


# --- cloud tokens -----------------------------------------------------------

@pytest.fixture
def cloud(monkeypatch: pytest.MonkeyPatch):
    fake = FakeKeyring({(KEYRING_SERVICE, CLOUD_TOKENS_KEY): json.dumps({"gdrive:a": "tok-a"})})
    monkeypatch.setattr(cloud_auth, "HAS_KEYRING", True)
    monkeypatch.setattr(cloud_auth, "keyring", fake, raising=False)
    CloudAuthManager.reset_cache()
    yield CloudAuthManager(), fake
    CloudAuthManager.reset_cache()


def _stored_tokens(fake: FakeKeyring) -> dict:
    return json.loads(fake.store[(KEYRING_SERVICE, CLOUD_TOKENS_KEY)])


def test_cloud_failed_read_blocks_overwrite(cloud) -> None:
    auth, fake = cloud
    fake.fail_reads = 100
    with pytest.raises(RuntimeError):
        auth.save_tokens("dropbox", "b", "tok-b")
    assert _stored_tokens(fake) == {"gdrive:a": "tok-a"}


def test_cloud_failed_read_then_recovery_merges(cloud) -> None:
    auth, fake = cloud
    fake.fail_reads = 1
    assert CloudAuthManager._load_all_tokens() == {}
    auth.save_tokens("dropbox", "b", "tok-b")
    assert _stored_tokens(fake) == {"gdrive:a": "tok-a", "dropbox:b": "tok-b"}


def test_cloud_clear_after_failed_read_keeps_blob(cloud) -> None:
    auth, fake = cloud
    fake.fail_reads = 1
    auth.clear_tokens("gdrive", "zzz")
    assert _stored_tokens(fake) == {"gdrive:a": "tok-a"}


def test_rename_with_failed_read_still_renames_metadata(manager) -> None:
    cm, fake = manager
    fake.fail_reads = 100
    renamed = ConnectionConfig(label="renamed", scheme="sftp", host="h", save_password=True)
    with pytest.raises(CredentialStoreError):
        cm.update_connection("old", renamed)
    assert cm.get_connection("renamed") is not None
    assert cm.get_connection("old") is None
    assert _stored_passwords(fake) == {"old": "secret"}
