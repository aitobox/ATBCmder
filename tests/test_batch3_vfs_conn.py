"""Comprehensive unit tests for Batch 3 VFS connection, auth, config, session cache, and cloud drivers."""

from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.vfs import cloud_auth, connection_manager, dropbox_vfs, vfs_config
from atbcmder.vfs.base_network import VFSURL, parse_vfs_url
from atbcmder.vfs.cloud_auth import CloudAuthManager, get_client_credentials
from atbcmder.vfs.connection_manager import (
    KEYRING_SERVICE,
    ConnectionConfig,
    ConnectionManager,
    CredentialStoreError,
)
from atbcmder.vfs.dropbox_vfs import DropboxVFS
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.vfs.gdrive_vfs import GDriveVFS
from atbcmder.vfs.session_cache import _VFSSessionCache
from atbcmder.vfs.vfs_config import VFSConfig


class _FakeKeyring:
    """In-memory keyring with configurable read/write failure modes."""

    def __init__(self, initial: dict[tuple[str, str], str] | None = None) -> None:
        self.store: dict[tuple[str, str], str] = dict(initial or {})
        self.fail_reads = False
        self.fail_writes = False
        self.raise_missing_on_delete = False

    def get_password(self, service: str, user: str) -> str | None:
        if self.fail_reads:
            raise RuntimeError("keychain locked")
        return self.store.get((service, user))

    def set_password(self, service: str, user: str, value: str) -> None:
        if self.fail_writes:
            raise RuntimeError("write denied")
        self.store[(service, user)] = value

    def delete_password(self, service: str, user: str) -> None:
        if self.fail_writes:
            raise RuntimeError("write denied")
        if (service, user) not in self.store and self.raise_missing_on_delete:
            from keyring.errors import PasswordDeleteError
            raise PasswordDeleteError("missing")
        self.store.pop((service, user), None)


@pytest.fixture
def isolated_vfs_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, _FakeKeyring]:
    cfg_file = tmp_path / "atbvfs.xml"
    monkeypatch.setattr(vfs_config, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(vfs_config, "_VFS_CONFIG_FILE", cfg_file)
    VFSConfig._instance = None

    fake = _FakeKeyring()
    monkeypatch.setattr(connection_manager, "HAS_KEYRING", True)
    monkeypatch.setattr(connection_manager, "_keyring", lambda: fake)
    monkeypatch.setattr(cloud_auth, "HAS_KEYRING", True)
    monkeypatch.setattr(cloud_auth, "keyring", fake, raising=False)
    CloudAuthManager.reset_cache()

    yield cfg_file, fake

    VFSConfig._instance = None
    CloudAuthManager.reset_cache()


# ---------------------------------------------------------------------------
# P1-145: URI construction & parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scheme", ["sftp", "smb", "webdav", "webdavs", "ftp", "ftps"])
def test_p1_145_connection_config_uri_omits_anonymous_when_user_empty(scheme: str) -> None:
    cfg = ConnectionConfig(label="srv", scheme=scheme, host="example.com", remote_path="/data")
    assert "anonymous@" not in cfg.uri
    parsed = parse_vfs_url(cfg.uri)
    assert parsed is not None
    assert parsed.user == ""
    assert parsed.path == "/data"


def test_p1_145_connection_config_accepts_name_alias_without_polluting_fields() -> None:
    from dataclasses import asdict, fields

    cfg = ConnectionConfig(name="srv", scheme="sftp", host="example.com", remote_path="/data")
    assert cfg.label == "srv"
    assert "name" not in {f.name for f in fields(ConnectionConfig)}
    assert "name" not in asdict(cfg)
    assert cfg.uri == "vfs://sftp://example.com/data"


def test_p1_145_uri_encodes_and_roundtrips_special_usernames() -> None:
    for username in ["alice@corp.com", "DOMAIN\\bob:1", "u#1?x=2", "user name", "100%user"]:
        url_obj = VFSURL(
            scheme="sftp",
            user=username,
            password="",
            host="files.example.com",
            port=2222,
            path="/home/work",
        )
        uri = url_obj.uri
        parsed = parse_vfs_url(uri)
        assert parsed is not None
        assert parsed.user == username
        assert parsed.host == "files.example.com"
        assert parsed.port == 2222
        assert parsed.path == "/home/work"

        conn = ConnectionConfig(
            label="c",
            scheme="webdavs",
            host="dav.example.com",
            port=443,
            user=username,
            remote_path="/dav",
        )
        parsed_conn = parse_vfs_url(conn.uri)
        assert parsed_conn is not None
        assert parsed_conn.user == username


@pytest.mark.parametrize(
    "remote_path",
    [
        "/docs/issue #1.txt",
        "/docs/what?why=1&z=2.txt",
        "/docs/a?b#c?d#e.txt",
        "/docs/trailing_q?",
        "/docs/trailing_hash#",
        "/docs/100%23literal%3Fname.txt",
        "/My Docs/中文目录/file #2?.md",
    ],
)
def test_p1_145_uri_and_parse_preserve_hash_question_and_percent_paths(remote_path: str) -> None:
    url_obj = VFSURL(scheme="sftp", user="alice", password="", host="host.example", port=22, path=remote_path)
    parsed = parse_vfs_url(url_obj.uri)
    assert parsed is not None
    assert parsed.path == remote_path

    conn = ConnectionConfig(label="c", scheme="sftp", host="host.example", port=22, user="alice", remote_path=remote_path)
    parsed_conn = parse_vfs_url(conn.uri)
    assert parsed_conn is not None
    assert parsed_conn.path == remote_path

    # Raw unquoted URI passed directly to parse_vfs_url must not truncate at '?' or '#'
    if "%" not in remote_path:
        raw_uri = f"vfs://sftp://alice@host.example:22{remote_path}"
        parsed_raw = parse_vfs_url(raw_uri)
        assert parsed_raw is not None
        assert parsed_raw.path == remote_path


def test_p1_145_cloud_and_ipv6_and_malformed_port() -> None:
    cloud = VFSURL(scheme="gdrive", user="user@gmail.com", password="", host="", port=0, path="/A#1/B?2")
    parsed_cloud = parse_vfs_url(cloud.uri)
    assert parsed_cloud is not None
    assert parsed_cloud.user == "user@gmail.com"
    assert parsed_cloud.path == "/A#1/B?2"

    v6 = VFSURL(scheme="sftp", user="u", password="", host="::1", port=22, path="/root")
    parsed_v6 = parse_vfs_url(v6.uri)
    assert parsed_v6 is not None
    assert parsed_v6.host == "::1"
    assert parsed_v6.port == 22

    assert parse_vfs_url("vfs://sftp://host:notaport/path") is None


# ---------------------------------------------------------------------------
# P1-146: Keychain cache integrity & secret clearing
# ---------------------------------------------------------------------------


def test_p1_146_cloud_auth_cache_not_poisoned_on_write_failure(isolated_vfs_env: tuple[Path, _FakeKeyring]) -> None:
    _, fake = isolated_vfs_env
    auth = CloudAuthManager()
    auth.save_tokens("gdrive", "a@gmail.com", "tok-a")
    assert auth.load_tokens("gdrive", "a@gmail.com") == "tok-a"

    # Saving a second token when keyring fails must NOT poison memory cache
    fake.fail_writes = True
    with pytest.raises(RuntimeError, match="Failed to save cloud token"):
        auth.save_tokens("dropbox", "b@dropbox.com", "tok-b")
    assert auth.load_tokens("dropbox", "b@dropbox.com") is None
    assert auth.load_tokens("gdrive", "a@gmail.com") == "tok-a"

    # Clearing an existing token when keyring write fails must NOT clear cache
    auth.clear_tokens("gdrive", "a@gmail.com")
    fake.fail_writes = False
    assert auth.load_tokens("gdrive", "a@gmail.com") == "tok-a"

    # Deleting the last token when keyring delete fails must NOT clear cache
    fake.fail_writes = True
    auth.clear_tokens("gdrive", "a@gmail.com")
    fake.fail_writes = False
    assert auth.load_tokens("gdrive", "a@gmail.com") == "tok-a"

    # When PasswordDeleteError is raised on empty delete, clearing still succeeds
    fake.raise_missing_on_delete = True
    auth.clear_tokens("gdrive", "a@gmail.com")
    assert auth.load_tokens("gdrive", "a@gmail.com") is None


def test_p1_146_connection_manager_cache_not_poisoned_on_write_failure(
    isolated_vfs_env: tuple[Path, _FakeKeyring],
) -> None:
    _, fake = isolated_vfs_env
    cm = ConnectionManager()
    cm.add_connection(ConnectionConfig(label="srv1", scheme="sftp", host="h1", save_password=True, password="p1"))
    assert cm.get_password("srv1") == "p1"

    fake.fail_writes = True
    with pytest.raises(CredentialStoreError):
        cm.add_connection(ConnectionConfig(label="srv2", scheme="sftp", host="h2", save_password=True, password="p2"))
    assert cm.get_password("srv2") == ""

    with pytest.raises(CredentialStoreError):
        cm.update_connection("srv1", ConnectionConfig(label="srv1", scheme="sftp", host="h1", save_password=True, password="p1-new"))
    assert cm.get_password("srv1") == "p1"

    fake.fail_writes = False
    stored = json.loads(fake.store[(KEYRING_SERVICE, "VFS_Passwords_JSON")])
    assert stored == {"srv1": "p1"}


def test_p1_146_saved_password_and_oauth_secrets_can_be_cleared(
    isolated_vfs_env: tuple[Path, _FakeKeyring],
) -> None:
    _, fake = isolated_vfs_env
    # Seed a legacy per-connection keyring item too
    fake.store[(KEYRING_SERVICE, "LegacySrv")] = "legacy-secret"

    cm = ConnectionManager()
    cm.add_connection(ConnectionConfig(label="LegacySrv", scheme="sftp", host="h", save_password=True, password="pw1"))
    assert cm.get_password("LegacySrv") == "pw1"

    # Clear password while keeping save_password=True
    cm.update_connection("LegacySrv", ConnectionConfig(label="LegacySrv", scheme="sftp", host="h", save_password=True, password=""))
    assert cm.get_password("LegacySrv") == ""
    assert (KEYRING_SERVICE, "LegacySrv") not in fake.store

    # Cloud OAuth secrets: save both, clear secret only (PKCE), then clear both
    cm.add_connection(
        ConnectionConfig(
            label="GDrive",
            scheme="gdrive",
            user="u@gmail.com",
            custom_client_id="cid-1",
            custom_client_secret="sec-1",
        )
    )
    assert cm.get_client_credentials("GDrive") == ("cid-1", "sec-1")

    cm.update_connection(
        "GDrive",
        ConnectionConfig(
            label="GDrive",
            scheme="gdrive",
            user="u@gmail.com",
            custom_client_id="cid-1",
            custom_client_secret="",
        ),
    )
    assert cm.get_client_credentials("GDrive") == ("cid-1", "")

    cm.update_connection(
        "GDrive",
        ConnectionConfig(
            label="GDrive",
            scheme="gdrive",
            user="u@gmail.com",
            custom_client_id="",
            custom_client_secret="",
        ),
    )
    assert cm.get_client_credentials("GDrive") == ("", "")
    assert (KEYRING_SERVICE, "VFS_Passwords_JSON") not in fake.store


def test_p1_146_rename_preserves_old_credentials_when_write_fails(
    isolated_vfs_env: tuple[Path, _FakeKeyring],
) -> None:
    _, fake = isolated_vfs_env
    cm = ConnectionManager()
    cm.add_connection(ConnectionConfig(label="OldName", scheme="sftp", host="h", save_password=True, password="pw"))

    fake.fail_writes = True
    with pytest.raises(CredentialStoreError):
        cm.update_connection("OldName", ConnectionConfig(label="NewName", scheme="sftp", host="h", save_password=True, password="pw2"))

    fake.fail_writes = False
    stored = json.loads(fake.store[(KEYRING_SERVICE, "VFS_Passwords_JSON")])
    assert stored == {"OldName": "pw"}


# ---------------------------------------------------------------------------
# P1-148: Cloud PKCE, lock contention, GDrive root safety, Dropbox upload loop
# ---------------------------------------------------------------------------


def test_p1_148_pkce_without_secret_does_not_fallback_to_placeholders(monkeypatch: pytest.MonkeyPatch) -> None:
    cid, sec = get_client_credentials(
        "gdrive",
        custom_client_id="real-pkce-cid.apps.googleusercontent.com",
        custom_client_secret="YOUR_GOOGLE_CLIENT_SECRET",
    )
    assert cid == "real-pkce-cid.apps.googleusercontent.com"
    assert sec == ""

    gd = GDriveVFS(
        VFSURL("gdrive", "u@gmail.com", "", "", 0, "/"),
        custom_client_id="real-pkce-cid.apps.googleusercontent.com",
        custom_client_secret="",
    )
    assert gd._client_id == "real-pkce-cid.apps.googleusercontent.com"
    assert gd._client_secret == ""

    db = DropboxVFS(
        VFSURL("dropbox", "u@dropbox.com", "", "", 0, "/"),
        custom_client_id="real-dbx-pkce-key",
        custom_client_secret="",
    )
    assert db._app_key == "real-dbx-pkce-key"
    assert db._app_secret == ""

    # Verify connect() passes None instead of placeholder secret
    with patch("atbcmder.vfs.gdrive_vfs.CloudAuthManager") as gd_auth, \
         patch("atbcmder.vfs.gdrive_vfs.Credentials") as gd_creds, \
         patch("atbcmder.vfs.gdrive_vfs.build") as gd_build:
        gd_auth.return_value.load_tokens.return_value = "rt"
        gd_build.return_value.about.return_value.get.return_value.execute.return_value = {"storageQuota": {}}
        assert gd.connect() is True
        assert gd_creds.call_args.kwargs["client_secret"] is None

    with patch("atbcmder.vfs.dropbox_vfs.CloudAuthManager") as db_auth, \
         patch("atbcmder.vfs.dropbox_vfs.dropbox.Dropbox") as db_cls:
        db_auth.return_value.load_tokens.return_value = "rt"
        assert db.connect() is True
        assert db_cls.call_args.kwargs["app_secret"] is None


def test_p1_148_exchange_code_pkce_dropbox_and_gdrive(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    # 1. Dropbox PKCE: no Basic header, client_id in form body
    captured: dict[str, Any] = {}

    class _Resp:
        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *a: Any) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"access_token": "at", "refresh_token": "rt", "account_id": "acc"}).encode()

    def _urlopen(req: Any, timeout: float = 0) -> _Resp:
        captured["headers"] = dict(req.header_items())
        captured["body"] = urllib.parse.parse_qs(req.data.decode())
        return _Resp()

    fake_dbx = types.ModuleType("dropbox")

    class _Dbx:
        def __init__(self, *_a: Any) -> None:
            pass

        def users_get_current_account(self) -> Any:
            raise RuntimeError("offline")

    fake_dbx.Dropbox = _Dbx  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "dropbox", fake_dbx)
    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)

    tokens = CloudAuthManager().exchange_code(
        "dropbox",
        "auth-code",
        "http://127.0.0.1:53682/callback",
        custom_client_id="pkce_app_key",
        custom_client_secret="",
        code_verifier="pkce_verifier",
    )
    assert tokens["refresh_token"] == "rt"
    assert "Authorization" not in captured["headers"]
    assert captured["body"]["client_id"] == ["pkce_app_key"]
    assert captured["body"]["code_verifier"] == ["pkce_verifier"]

    # 2. GDrive PKCE: client_secret is None and include_client_id=True is passed to fetch_token
    flow_mock = MagicMock()
    flow_mock.credentials.refresh_token = "gd-rt"
    flow_mock.credentials.token = "gd-at"
    with patch("google_auth_oauthlib.flow.Flow.from_client_config", return_value=flow_mock) as from_cfg:
        gd_tokens = CloudAuthManager().exchange_code(
            "gdrive",
            "gd-code",
            "http://127.0.0.1:1/callback",
            custom_client_id="gd-pkce-cid",
            custom_client_secret="",
            code_verifier="gd-verifier",
        )
    assert gd_tokens["refresh_token"] == "gd-rt"
    assert from_cfg.call_args.args[0]["installed"]["client_secret"] is None
    flow_mock.fetch_token.assert_called_once_with(code="gd-code", include_client_id=True)


def test_p1_148_gdrive_root_safety_and_missing_rename_parent() -> None:
    vfs = GDriveVFS(VFSURL("gdrive", "u@gmail.com", "", "", 0, "/"), custom_client_id="cid")
    vfs._connected = True
    service = MagicMock()
    vfs._service = service
    vfs._path_cache["/doc.txt"] = "id_doc"

    for root_path in ("/", "", "///"):
        assert vfs.remove(root_path) is False
        assert vfs.rmdir(root_path) is False
        assert "root" in vfs.last_error.lower()

    assert vfs.rename("/", "/new") is False
    assert vfs.rename("/doc.txt", "/") is False
    assert not service.files.return_value.update.called

    # Moving to non-existent parent must fail instead of silently renaming in old parent
    vfs._path_cache["/"] = "root"
    service.files.return_value.list.return_value.execute.return_value = {"files": []}
    assert vfs.rename("/doc.txt", "/missing_folder/doc.txt") is False
    assert not service.files.return_value.update.called


def test_p1_148_no_lock_contention_during_cloud_transfers(tmp_path: Path) -> None:
    # 1. GDrive: get_disk_usage() succeeds concurrently while download() is mid-chunk
    gd = GDriveVFS(VFSURL("gdrive", "u@gmail.com", "", "", 0, "/"), custom_client_id="cid")
    gd._connected = True
    gd._service = MagicMock()
    gd._storage_quota = (1000, 100, 900)
    gd._storage_quota_time = 10**12  # fresh
    gd._path_cache["/big.bin"] = "file_1"

    entered = threading.Event()
    release = threading.Event()

    class _SlowDownload:
        def __init__(self, fd: Any, req: Any) -> None:
            self._fd = fd

        def next_chunk(self) -> tuple[Any, bool]:
            entered.set()
            release.wait(timeout=5)
            self._fd.write(b"abc")
            return None, True

    dl_done: list[bool] = []
    with patch("atbcmder.vfs.gdrive_vfs.MediaIoBaseDownload", _SlowDownload):
        t = threading.Thread(target=lambda: dl_done.append(gd.download("/big.bin", str(tmp_path / "gd.bin"))))
        t.start()
        assert entered.wait(timeout=2)
        quota_result: list[tuple[int, int, int]] = []
        q_thread = threading.Thread(target=lambda: quota_result.append(gd.get_disk_usage()))
        q_thread.start()
        q_thread.join(timeout=1.5)
        assert not q_thread.is_alive(), "GDriveVFS._lock was held across download!"
        assert quota_result == [(1000, 100, 900)]
        release.set()
        t.join(timeout=2)
        assert dl_done == [True]

    # 2. Dropbox: stat('/') and get_disk_usage() succeed concurrently while download() is mid-stream
    db = DropboxVFS(VFSURL("dropbox", "u@dropbox.com", "", "", 0, "/"), custom_client_id="cid")
    db._connected = True
    db._client = MagicMock()
    db._storage_quota = (2000, 500, 1500)
    db._storage_quota_time = 10**12

    db_entered = threading.Event()
    db_release = threading.Event()

    def _slow_chunks(chunk_size: int = 1024):
        db_entered.set()
        db_release.wait(timeout=5)
        yield b"xyz"

    resp = MagicMock()
    resp.iter_content.side_effect = _slow_chunks
    meta = MagicMock(size=3)
    db._client.files_download.return_value = (meta, resp)

    db_done: list[bool] = []
    t2 = threading.Thread(target=lambda: db_done.append(db.download("/big.bin", str(tmp_path / "db.bin"))))
    t2.start()
    assert db_entered.wait(timeout=2)
    stat_res: list[Any] = []
    st_thread = threading.Thread(target=lambda: stat_res.append(db.stat("/")))
    st_thread.start()
    st_thread.join(timeout=1.5)
    assert not st_thread.is_alive(), "DropboxVFS._lock was held across download!"
    assert stat_res and stat_res[0].path == "/"
    db_release.set()
    t2.join(timeout=2)
    assert db_done == [True]


def test_p1_148_dropbox_chunked_upload_loop_variants(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dropbox_vfs, "CHUNK_SIZE", 4)
    monkeypatch.setattr(dropbox_vfs, "LARGE_FILE_THRESHOLD", 3)

    def _make_dbx() -> tuple[DropboxVFS, list[tuple[str, bytes, int]]]:
        calls: list[tuple[str, bytes, int]] = []
        client = MagicMock()

        def _start(data: bytes) -> MagicMock:
            calls.append(("start", data, 0))
            return MagicMock(session_id="sess-1")

        def _append(data: bytes, cursor: Any) -> None:
            calls.append(("append", data, cursor.offset))

        def _finish(data: bytes, cursor: Any, commit: Any) -> None:
            calls.append(("finish", data, cursor.offset))

        client.files_upload_session_start.side_effect = _start
        client.files_upload_session_append_v2.side_effect = _append
        client.files_upload_session_finish.side_effect = _finish

        vfs = DropboxVFS(VFSURL("dropbox", "u@dropbox.com", "", "", 0, "/"), custom_client_id="cid")
        vfs._connected = True
        vfs._client = client
        return vfs, calls

    # Case 1: exact multiple of CHUNK_SIZE (8 bytes = 4 + 4)
    f8 = tmp_path / "f8.bin"
    f8.write_bytes(b"AAAABBBB")
    vfs, calls = _make_dbx()
    progress: list[tuple[int, int]] = []
    assert vfs.upload(str(f8), "/f8.bin", progress_callback=lambda d, t: progress.append((d, t))) is True
    assert calls == [("start", b"AAAA", 0), ("finish", b"BBBB", 4)]
    assert progress == [(4, 8), (8, 8)]

    # Case 2: 10 bytes = 4 + 4 + 2
    f10 = tmp_path / "f10.bin"
    f10.write_bytes(b"AAAABBBBCC")
    vfs, calls = _make_dbx()
    assert vfs.upload(str(f10), "/f10.bin") is True
    assert calls == [("start", b"AAAA", 0), ("append", b"BBBB", 4), ("finish", b"CC", 8)]

    # Case 3: LARGE_FILE_THRESHOLD < size <= CHUNK_SIZE (4 bytes): still commits via finish!
    f4 = tmp_path / "f4.bin"
    f4.write_bytes(b"ABCD")
    vfs, calls = _make_dbx()
    assert vfs.upload(str(f4), "/f4.bin") is True
    assert calls == [("start", b"ABCD", 0), ("finish", b"", 4)]

    # Case 4: Truncated file where getsize > actual bytes read -> must not infinite loop
    f_trunc = tmp_path / "ftrunc.bin"
    f_trunc.write_bytes(b"123456")
    vfs, calls = _make_dbx()
    monkeypatch.setattr("os.path.getsize", lambda _p: 100)
    assert vfs.upload(str(f_trunc), "/ftrunc.bin") is True
    assert calls == [("start", b"1234", 0), ("finish", b"56", 4)]

    # Case 5: Mid-upload cancellation aborts without calling finish
    vfs, calls = _make_dbx()

    def _cancel(_done: int, _total: int) -> None:
        raise VFSTransferCancelledError("stop")

    assert vfs.upload(str(f10), "/cancel.bin", progress_callback=_cancel) is False
    assert vfs.last_error == "Cancelled"
    assert not any(c[0] == "finish" for c in calls)


# ---------------------------------------------------------------------------
# P1-151: VFSSessionCache key normalization & close_all isolation
# ---------------------------------------------------------------------------


def test_p1_151_session_cache_normalizes_port_and_case() -> None:
    cache = _VFSSessionCache()
    cache.register_temp_password("vfs://sftp://alice@MyHost.EXAMPLE/dir1", "secret-pw")
    cache.register_temp_private_key("vfs://sftp://alice@MYHOST.example:22/dir2", "/tmp/id_ed25519")
    cache.register_temp_client_credentials("vfs://gdrive://Alice@Gmail.COM/Docs", "cid-1", "sec-1")

    captured: list[tuple[VFSURL, dict[str, Any]]] = []

    def _fake_create_driver(url_obj: VFSURL, **kwargs: Any) -> MagicMock:
        captured.append((url_obj, kwargs))
        drv = MagicMock()
        drv.is_connected = True
        drv.connect.return_value = True
        return drv

    with patch("atbcmder.vfs.session_cache.create_driver", side_effect=_fake_create_driver), \
         patch("atbcmder.vfs.connection_manager.ConnectionManager") as mock_cm:
        mock_cm.return_value.list_connections.return_value = []
        drv1 = cache.get_or_connect("vfs://sftp://alice@myhost.example:22/other")
        drv2 = cache.get_or_connect("vfs://sftp://alice@MYHOST.EXAMPLE/another")
        assert drv1 is not None and drv1 is drv2
        assert captured[0][0].password == "secret-pw"
        assert captured[0][1]["private_key"] == "/tmp/id_ed25519"

        gd1 = cache.get_or_connect("vfs://gdrive://alice@gmail.com/")
        gd2 = cache.get_or_connect("vfs://gdrive://ALICE@GMAIL.COM/Sub")
        assert gd1 is not None and gd1 is gd2
        assert captured[1][1]["custom_client_id"] == "cid-1"
        assert captured[1][1]["custom_client_secret"] == "sec-1"


def test_p1_151_close_all_isolates_driver_close_exceptions() -> None:
    cache = _VFSSessionCache()
    d1 = MagicMock()
    d1.close.side_effect = RuntimeError("socket hung up")
    d2 = MagicMock()
    d3 = MagicMock()
    cache._sessions = {
        "sftp://u@h1:22": d1,
        "sftp://u@h2:22": d2,
        "ftp://u@h3:21": d3,
    }

    mock_vm = MagicMock()
    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance", return_value=mock_vm):
        cache.close_all()

    assert d1.close.called
    assert d2.close.called
    assert d3.close.called
    assert cache._sessions == {}
    mock_vm.clear_cache.assert_called_once()


# ---------------------------------------------------------------------------
# P1-153: VFSConfig schema coercion & corrupt XML protection
# ---------------------------------------------------------------------------


def test_p1_153_vfs_config_preserves_numeric_and_bool_string_fields(
    isolated_vfs_env: tuple[Path, _FakeKeyring],
) -> None:
    cfg_file, fake = isolated_vfs_env
    cm = ConnectionManager()
    orig = ConnectionConfig(
        label="007",
        scheme="sftp",
        host="123",
        port=2222,
        user="007",
        password="pw",
        remote_path="/1.20",
        save_password=True,
        timeout=45,
        encoding="8859",
        passive_mode=False,
        verify_ssl=False,
        private_key="true",
    )
    assert cm.add_connection(orig)

    # Reset singleton to force a real XML read from disk
    VFSConfig._instance = None
    cm2 = ConnectionManager()
    loaded = cm2.get_connection("007")
    assert loaded is not None
    assert loaded.label == "007" and isinstance(loaded.label, str)
    assert loaded.host == "123" and isinstance(loaded.host, str)
    assert loaded.user == "007" and isinstance(loaded.user, str)
    assert loaded.remote_path == "/1.20" and isinstance(loaded.remote_path, str)
    assert loaded.encoding == "8859" and isinstance(loaded.encoding, str)
    assert loaded.private_key == "true" and isinstance(loaded.private_key, str)
    assert loaded.port == 2222 and isinstance(loaded.port, int)
    assert loaded.timeout == 45 and isinstance(loaded.timeout, int)
    assert loaded.save_password is True
    assert loaded.passive_mode is False
    assert loaded.verify_ssl is False
    assert cm2.get_password("007") == "pw"

    # Legacy XML migration with numeric client credentials must not crash .strip()
    VFSConfig._instance = None
    cfg_file.write_text(
        '<?xml version="1.0"?><VFSCONFIG><connections><Item>'
        '<label Value="123" /><scheme Value="gdrive" /><user Value="007" />'
        '<custom_client_id Value="999001" /><custom_client_secret Value="007" />'
        "</Item></connections></VFSCONFIG>",
        encoding="utf-8",
    )
    cm3 = ConnectionManager()
    assert cm3.get_client_credentials("123") == ("999001", "007")


def test_p1_153_corrupt_vfs_xml_sets_load_failed_and_refuses_overwrite(
    isolated_vfs_env: tuple[Path, _FakeKeyring],
) -> None:
    cfg_file, _ = isolated_vfs_env
    corrupt_bytes = b"<VFSCONFIG><connections><Item><label Value='Important'"
    cfg_file.write_bytes(corrupt_bytes)

    vc = VFSConfig()
    vc.load()
    assert vc.load_failed is True
    assert vc.get_connections() == []

    # Direct save() or ConnectionManager.add_connection() must NOT overwrite corrupt XML
    vc.set_connections([{"label": "Replacement", "scheme": "sftp", "host": "h"}])
    vc.save()
    assert cfg_file.read_bytes() == corrupt_bytes

    cm = ConnectionManager()
    cm.add_connection(ConnectionConfig(label="NewServer", scheme="sftp", host="new.host"))
    assert cfg_file.read_bytes() == corrupt_bytes

    # Repairing the file on disk clears load_failed and re-enables save()
    valid_bytes = b'<?xml version="1.0"?><VFSCONFIG><connections><Item><label Value="Restored" /><scheme Value="sftp" /><host Value="h" /></Item></connections></VFSCONFIG>'
    cfg_file.write_bytes(valid_bytes)
    vc.load()
    assert vc.load_failed is False
    assert vc.get_connections()[0]["label"] == "Restored"
    vc.save()
    assert b"Restored" in cfg_file.read_bytes()
