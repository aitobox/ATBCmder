"""Regression tests for #229: FTPS certificate checks, exact credential matching,
per-call SSH host-key decisions and the known_hosts trailing newline."""

from __future__ import annotations

import ssl
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.vfs import vfs_manager
from atbcmder.vfs.session_cache import _VFSSessionCache
from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.ftp_vfs import FTPVFS
from atbcmder.vfs.ftps_fsspec import ATBFTPSFileSystem, ftps_ssl_context


# ── FTPS certificate verification ──────────────────────────────────────────

def test_default_context_verifies_certificates() -> None:
    ctx = ftps_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True


def test_explicit_opt_out_is_unverified() -> None:
    ctx = ftps_ssl_context(False)
    assert ctx.verify_mode == ssl.CERT_NONE
    assert ctx.check_hostname is False


@pytest.mark.parametrize("verify", [True, False])
def test_ftplib_driver_passes_context(verify: bool) -> None:
    with patch("ftplib.FTP_TLS") as cls:
        cls.return_value = MagicMock()
        vfs = FTPVFS(VFSURL("ftps", "u", "p", "h", 21, "/"), tls=True, verify_ssl=verify)
        assert vfs.connect() is True
    ctx = cls.call_args.kwargs["context"]
    assert isinstance(ctx, ssl.SSLContext)
    assert (ctx.verify_mode == ssl.CERT_REQUIRED) is verify


@pytest.mark.parametrize("verify", [True, False])
def test_fsspec_ftps_verifies_and_protects_data_channel(verify: bool) -> None:
    with patch("ftplib.FTP_TLS") as cls:
        ftp = MagicMock()
        cls.return_value = ftp
        fs = ATBFTPSFileSystem(host="h", port=21, username="u", password="p", verify_ssl=verify)
        ctx = cls.call_args.kwargs["context"]
        assert (ctx.verify_mode == ssl.CERT_REQUIRED) is verify
        ftp.login.assert_called_once_with("u", "p", "")
        assert ftp.prot_p.called
        # A reconnect must protect the data channel again.
        ftp.prot_p.reset_mock()
        fs._connect()
        ftp.prot_p.assert_called_once()


def test_vfs_manager_uses_hardened_ftps_and_honours_verify_ssl(monkeypatch: pytest.MonkeyPatch) -> None:
    created: dict = {}

    class FakeFS:
        def __init__(self, **kwargs: object) -> None:
            created.update(kwargs)

    monkeypatch.setattr("atbcmder.vfs.ftps_fsspec.ATBFTPSFileSystem", FakeFS)
    monkeypatch.setattr(vfs_manager, "_resolve_connection_options", lambda *a: {"verify_ssl": False})
    mgr = vfs_manager.VFSManager()
    fs, _ = mgr.get_fs("vfs://ftps://u:p@issue229.example:2121/pub")
    assert isinstance(fs, FakeFS)
    assert created["verify_ssl"] is False
    assert "tls" not in created
    mgr.remove_from_cache("vfs://ftps://u:p@issue229.example:2121/pub")


# ── Exact credential matching ──────────────────────────────────────────────

@pytest.mark.parametrize(
    "saved, wanted, expected",
    [
        (("ftp", "h", "bob", 0), ("ftp", "h", "bob", 21), True),       # default port
        (("ftp", "H", "bob", 21), ("ftp", "h", "bob", None), True),    # host case
        (("ftp", "h", "bob", 2121), ("ftp", "h", "bob", 21), False),   # other port
        (("ftp", "h", "bob", 0), ("ftp", "h", "", 21), False),         # URL without user
        (("ftp", "h", "", 0), ("ftp", "h", "", 21), True),
        (("ftp", "h", "bob", 0), ("ftp", "h", "alice", 21), False),
        (("ftp", "h", "bob", 0), ("ftp", "", "bob", 21), False),       # no host
        (("ftps", "h", "bob", 0), ("ftp", "h", "bob", 21), False),
    ],
)
def test_credentials_match(saved: tuple, wanted: tuple, expected: bool) -> None:
    assert vfs_manager._credentials_match(*saved, *wanted) is expected


def _patch_stores(monkeypatch: pytest.MonkeyPatch, temp: list, conns: list, pwds: dict) -> None:
    cache = SimpleNamespace(
        iter_temp_password_items=lambda: temp,
        iter_session_items=lambda: [],
        iter_temp_private_key_items=lambda: [],
        session_key=lambda uri: uri,
        get_temp_options=lambda key: None,
        saved_options=_VFSSessionCache().saved_options,
    )
    cm = SimpleNamespace(list_connections=lambda: conns, get_password=lambda label: pwds.get(label, ""))
    monkeypatch.setattr("atbcmder.vfs.session_cache.VFSSessionCache", cache)
    monkeypatch.setattr("atbcmder.vfs.connection_manager.ConnectionManager", lambda: cm)


def test_saved_password_requires_matching_port_and_user(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = SimpleNamespace(label="L", scheme="ftp", host="h", user="bob", port=2121, verify_ssl=True)
    _patch_stores(monkeypatch, [], [conn], {"L": "secret"})
    assert vfs_manager._resolve_password("ftp", "h", "bob", 21) == ""
    assert vfs_manager._resolve_password("ftp", "h", "", 2121) == ""
    assert vfs_manager._resolve_password("ftp", "h", "bob", 2121) == "secret"


def test_session_password_requires_exact_match(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_stores(monkeypatch, [("sftp://bob@h:22", "tmp")], [], {})
    assert vfs_manager._resolve_password("sftp", "h", "", 22) == ""
    assert vfs_manager._resolve_password("sftp", "h", "bob", 2222) == ""
    assert vfs_manager._resolve_password("sftp", "h", "bob", None) == "tmp"


def test_connection_options_require_exact_match(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = SimpleNamespace(label="L", scheme="ftps", host="h", user="bob", port=0, verify_ssl=False)
    _patch_stores(monkeypatch, [], [conn], {})
    assert vfs_manager._resolve_connection_options("ftps", "h", "", 990) == {}
    assert vfs_manager._resolve_connection_options("ftps", "h", "bob", 990)["verify_ssl"] is False


# ── SSH host-key prompts and known_hosts ───────────────────────────────────

def test_concurrent_host_key_prompts_keep_their_own_decision(qapp: object, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.vfs import sftp_vfs

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(sftp_vfs, "_ui_host_key_bridge", None)
    ask = sftp_vfs.get_ui_host_key_callback()
    bridge = sftp_vfs._ui_host_key_bridge
    assert bridge is not None
    monkeypatch.setattr(bridge, "_PromptDialog", lambda host, fp, kt: host == "yes-host", raising=False)

    results: dict[str, bool] = {}

    def worker(host: str) -> None:
        results[host] = ask(host, "fp", "ssh-ed25519")

    threads = [threading.Thread(target=worker, args=(h,)) for h in ("yes-host", "no-host") * 3]
    for t in threads:
        t.start()
    from PySide6.QtCore import QCoreApplication
    while any(t.is_alive() for t in threads):
        QCoreApplication.processEvents()
    assert results == {"yes-host": True, "no-host": False}


def test_known_hosts_append_starts_on_new_line(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import paramiko
    from atbcmder.vfs import sftp_vfs

    kh = tmp_path / ".ssh" / "known_hosts"
    kh.parent.mkdir()
    kh.write_text("old.example ssh-ed25519 AAAA")  # no trailing newline
    monkeypatch.setattr(sftp_vfs, "_known_hosts_path", lambda: str(kh))

    key = paramiko.RSAKey.generate(1024)
    client = MagicMock()
    sftp_vfs._ATBHostKeyPolicy(lambda *a: True).missing_host_key(client, "new.example", key)

    lines = kh.read_text().splitlines()
    assert lines[0] == "old.example ssh-ed25519 AAAA"
    assert lines[1].startswith("new.example ssh-rsa ")
    assert kh.read_text().endswith("\n")
