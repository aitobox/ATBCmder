"""Batch 3 regression tests for VFS protocol drivers, VFSManager, and NetworkTransferWorker.

Covers:
- P1-147: FTPVFS symlink target stripping, stat('/'), and 550 encoding retry/reconnect
- P1-152: SFTPVFS connection liveness on ENOENT/EACCES and locked known_hosts writes
- P1-155: WebDAVVFS remote_root self-entry filtering and verify_ssl=False in streaming transfers
- P1-150: SambaMounter share-prefix boundary, atomic progress transfers, copystat isolation, mount matching
- P1-154: ATBFTPSFileSystem encoding/passive_mode on connect and SMB get_fs no fsspec fallback
- P1-149 + historical #19: NetworkTransferWorker confirm_overwrite=False vs options, skip counting,
  local move rmdir failure reporting, and O(1) post-rename completion in same-VFS moves.
"""

from __future__ import annotations

import errno
import ftplib
import os
import shutil
import ssl
import subprocess
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import paramiko
import pytest

from atbcmder.core.config import Config
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.vfs import sftp_vfs, vfs_manager
from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL, parse_vfs_url
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.vfs.ftp_vfs import FTPVFS
from atbcmder.vfs.ftps_fsspec import ATBFTPSFileSystem
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.samba_mounter import SambaMounter
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.sftp_vfs import SFTPVFS, _ATBHostKeyPolicy
from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.vfs.webdav_vfs import WebDAVVFS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _run_worker(
    worker: NetworkTransferWorker,
    *,
    answer: str | None = None,
) -> tuple[list[tuple[bool, str]], list[tuple[str, str]]]:
    finished: list[tuple[bool, str]] = []
    conflicts: list[tuple[str, str]] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    if answer is not None:
        def _on_conflict(src: str, dest: str) -> None:
            conflicts.append((src, dest))
            worker.resolve_conflict(answer)
        worker.conflict_detected.connect(_on_conflict)
    worker.run()
    return finished, conflicts


class _InMemoryTreeVFS(BaseNetworkVFS):
    """Minimal in-memory BaseNetworkVFS tracking stat/listdir call counts."""

    def __init__(self) -> None:
        super().__init__(VFSURL("sftp", "u", "", "h", 22, "/"))
        self._connected = True
        self.dirs: set[str] = {"/"}
        self.files: dict[str, bytes] = {}
        self.calls: list[tuple[str, str]] = []

    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def add_dir(self, path: str) -> None:
        self.dirs.add(path.rstrip("/") or "/")

    def add_file(self, path: str, data: bytes) -> None:
        self.files[path] = data

    def stat(self, path: str) -> RemoteEntry | None:
        self.calls.append(("stat", path))
        norm = path.rstrip("/") or "/"
        if norm in self.dirs:
            return RemoteEntry(name=os.path.basename(norm) or "/", path=norm, is_dir=True)
        if path in self.files:
            return RemoteEntry(
                name=os.path.basename(path),
                path=path,
                is_dir=False,
                size=len(self.files[path]),
            )
        return None

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        self.calls.append(("listdir", path))
        prefix = (path.rstrip("/") or "") + "/"
        out: list[RemoteEntry] = []
        for d in sorted(self.dirs):
            if d != "/" and d.startswith(prefix) and "/" not in d[len(prefix):]:
                out.append(RemoteEntry(name=os.path.basename(d), path=d, is_dir=True))
        for f, data in sorted(self.files.items()):
            if f.startswith(prefix) and "/" not in f[len(prefix):]:
                out.append(RemoteEntry(name=os.path.basename(f), path=f, is_dir=False, size=len(data)))
        return out

    def download(self, remote_path: str, local_path: str, progress_callback=None) -> bool:
        if remote_path not in self.files:
            return False
        Path(local_path).write_bytes(self.files[remote_path])
        return True

    def upload(self, local_path: str, remote_path: str, progress_callback=None) -> bool:
        self.files[remote_path] = Path(local_path).read_bytes()
        return True

    def rmdir(self, path: str) -> bool:
        norm = path.rstrip("/") or "/"
        if norm in self.dirs:
            self.dirs.discard(norm)
            return True
        return False

    def remove(self, path: str) -> bool:
        if path in self.files:
            del self.files[path]
            return True
        return False

    def mkdir(self, path: str) -> bool:
        self.dirs.add(path.rstrip("/") or "/")
        return True

    def rename(self, old_path: str, new_path: str) -> bool:
        self.calls.append(("rename", f"{old_path}->{new_path}"))
        if old_path not in self.dirs and old_path not in self.files:
            return False

        def _remap(p: str) -> str:
            if p == old_path or p.startswith(old_path.rstrip("/") + "/"):
                return new_path.rstrip("/") + p[len(old_path.rstrip("/")):]
            return p

        self.dirs = {_remap(d) for d in self.dirs}
        self.files = {_remap(k): v for k, v in self.files.items()}
        return True


# ---------------------------------------------------------------------------
# P1-147: FTPVFS
# ---------------------------------------------------------------------------


def test_p1_147_ftp_parse_list_line_strips_symlink_target_and_stat_finds_it() -> None:
    with patch("ftplib.FTP") as mock_ftp_cls:
        mock_ftp = MagicMock()
        mock_ftp_cls.return_value = mock_ftp
        mock_ftp.mlsd.side_effect = ftplib.error_perm("500 MLSD unsupported")
        mock_ftp.sendcmd.side_effect = ftplib.error_perm("550 MLST unsupported")

        def _retrlines(cmd: str, cb) -> None:
            cb("lrwxrwxrwx 1 ftp ftp 11 Jan 01 12:30 current -> /releases/v2")
            cb("lrwxrwxrwx 1 ftp ftp 15 Jan 01 12:30 my link -> other -> target")

        mock_ftp.retrlines.side_effect = _retrlines

        vfs = FTPVFS(VFSURL("ftp", "u", "p", "host", 21, "/pub"))
        assert vfs.connect() is True

        entries = vfs.listdir("/pub")
        assert [(e.name, e.path, e.is_link, e.is_dir) for e in entries] == [
            ("current", "/pub/current", True, False),
            ("my link", "/pub/my link", True, False),
        ]

        st = vfs.stat("/pub/current")
        assert st is not None
        assert st.name == "current"
        assert st.path == "/pub/current"
        assert st.is_link is True


def test_p1_147_ftp_stat_root_and_trailing_slash() -> None:
    with patch("ftplib.FTP") as mock_ftp_cls:
        mock_ftp = MagicMock()
        mock_ftp_cls.return_value = mock_ftp
        mock_ftp.sendcmd.side_effect = ftplib.error_perm("550 MLST unsupported")
        mock_ftp.mlsd.return_value = [
            ("pub", {"type": "dir"}),
        ]

        vfs = FTPVFS(VFSURL("ftp", "u", "p", "host", 21, "/"))
        assert vfs.connect() is True

        for root_path in ("/", "", "///"):
            root = vfs.stat(root_path)
            assert root is not None
            assert root.name == "/"
            assert root.path == "/"
            assert root.is_dir is True

        sub = vfs.stat("/pub/")
        assert sub is not None
        assert sub.name == "pub"
        assert sub.is_dir is True


def test_p1_147_ftp_550_on_ascii_path_does_not_reconnect_4x(tmp_path: Path) -> None:
    with patch("ftplib.FTP") as mock_ftp_cls:
        mock_ftp = MagicMock()
        mock_ftp_cls.return_value = mock_ftp
        mock_ftp.retrbinary.side_effect = ftplib.error_perm("550 File not found")
        mock_ftp.storbinary.side_effect = ftplib.error_perm("550 Permission denied")

        vfs = FTPVFS(VFSURL("ftp", "u", "p", "host", 21, "/"), encoding="utf-8")
        assert vfs.connect() is True
        assert mock_ftp_cls.call_count == 1

        dest = tmp_path / "dl.txt"
        assert vfs.download("/missing.txt", str(dest)) is False
        assert not dest.exists()
        assert "550" in vfs.last_error
        assert mock_ftp.retrbinary.call_count == 1
        assert mock_ftp.quit.call_count == 0
        assert mock_ftp_cls.call_count == 1
        assert vfs._encoding == "utf-8"

        src = tmp_path / "ul.txt"
        src.write_text("hello", encoding="utf-8")
        assert vfs.upload(str(src), "/readonly.txt") is False
        assert "550" in vfs.last_error
        assert mock_ftp.storbinary.call_count == 1
        assert mock_ftp.quit.call_count == 0
        assert mock_ftp_cls.call_count == 1
        assert vfs._encoding == "utf-8"


def test_p1_147_ftp_non_ascii_550_retries_encoding_without_reconnect_and_unicode_reconnects(tmp_path: Path) -> None:
    with patch("ftplib.FTP") as mock_ftp_cls:
        mock_ftp = MagicMock()
        mock_ftp_cls.return_value = mock_ftp

        tried_encs: list[str] = []

        def _fake_retr(cmd: str, cb) -> None:
            tried_encs.append(vfs._encoding)
            if vfs._encoding == "utf-8":
                raise ftplib.error_perm("550 No such file")
            cb(b"ok-bytes")

        mock_ftp.retrbinary.side_effect = _fake_retr

        vfs = FTPVFS(VFSURL("ftp", "u", "p", "host", 21, "/"), encoding="utf-8")
        assert vfs.connect() is True

        dest = tmp_path / "cjk.txt"
        assert vfs.download("/中文.txt", str(dest)) is True
        assert dest.read_bytes() == b"ok-bytes"
        assert tried_encs == ["utf-8", "gbk"]
        assert mock_ftp.quit.call_count == 0
        assert mock_ftp_cls.call_count == 1

        # UnicodeDecodeError in server reply must still reconnect and retry encoding.
        def _fake_unicode_fail(cmd: str, cb) -> None:
            if vfs._encoding == "gbk":
                raise UnicodeDecodeError("gbk", b"\xff", 0, 1, "bad byte")
            cb(b"recovered")

        mock_ftp.retrbinary.side_effect = _fake_unicode_fail
        dest2 = tmp_path / "cjk2.txt"
        assert vfs.download("/中文.txt", str(dest2)) is True
        assert dest2.read_bytes() == b"recovered"
        assert mock_ftp.quit.call_count == 1
        assert mock_ftp_cls.call_count == 2


# ---------------------------------------------------------------------------
# P1-152: SFTPVFS
# ---------------------------------------------------------------------------


def test_p1_152_sftp_file_errors_keep_session_connected(tmp_path: Path) -> None:
    with patch("paramiko.SSHClient") as mock_ssh_cls:
        mock_ssh = MagicMock()
        mock_transport = MagicMock()
        mock_transport.is_active.return_value = True
        mock_ssh.get_transport.return_value = mock_transport
        mock_sftp = MagicMock()
        mock_ssh.open_sftp.return_value = mock_sftp
        mock_ssh_cls.return_value = mock_ssh

        vfs = SFTPVFS(parse_vfs_url("vfs://sftp://u:p@host/"))
        assert vfs.connect() is True
        assert vfs.is_connected is True

        mock_sftp.remove.side_effect = FileNotFoundError(errno.ENOENT, "No such file")
        assert vfs.remove("/missing.txt") is False
        assert vfs._connected is True
        assert vfs.is_connected is True

        mock_sftp.rmdir.side_effect = PermissionError(errno.EACCES, "Permission denied")
        assert vfs.rmdir("/protected") is False
        assert vfs._connected is True
        assert vfs.is_connected is True

        mock_sftp.mkdir.side_effect = IOError("Failure")
        assert vfs.mkdir("/existing") is False
        assert vfs._connected is True

        # Subsequent success clears stale last_error.
        mock_sftp.mkdir.side_effect = None
        assert vfs.mkdir("/newdir") is True
        assert vfs.last_error == ""


def test_p1_152_sftp_transport_errors_mark_disconnected() -> None:
    with patch("paramiko.SSHClient") as mock_ssh_cls:
        mock_ssh = MagicMock()
        mock_transport = MagicMock()
        mock_transport.is_active.return_value = True
        mock_ssh.get_transport.return_value = mock_transport
        mock_sftp = MagicMock()
        mock_ssh.open_sftp.return_value = mock_sftp
        mock_ssh_cls.return_value = mock_ssh

        vfs = SFTPVFS(parse_vfs_url("vfs://sftp://u:p@host/"))

        for exc in (
            paramiko.SSHException("Channel closed"),
            ConnectionResetError(errno.ECONNRESET, "reset by peer"),
            EOFError("socket closed"),
        ):
            assert vfs.connect() is True
            mock_sftp.remove.side_effect = exc
            assert vfs.remove("/file.txt") is False
            assert vfs._connected is False

        # Even an OSError marks disconnected if the underlying transport died.
        assert vfs.connect() is True
        mock_transport.is_active.return_value = False
        mock_sftp.remove.side_effect = FileNotFoundError(errno.ENOENT, "No such file")
        assert vfs.remove("/file.txt") is False
        assert vfs._connected is False


def test_p1_152_known_hosts_writes_are_lock_serialized(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kh = tmp_path / ".ssh" / "known_hosts"
    kh.parent.mkdir()
    # Unterminated last line tests newline insertion under concurrency too.
    kh.write_text("existing.example ssh-ed25519 AAAA", encoding="utf-8")
    monkeypatch.setattr(sftp_vfs, "_known_hosts_path", lambda: str(kh))

    keys = [paramiko.RSAKey.generate(1024) for _ in range(4)]
    barrier = threading.Barrier(8)
    errors: list[BaseException] = []

    def _worker(idx: int) -> None:
        try:
            host = f"host-{idx % 4}.example"
            key = keys[idx % 4]
            policy = _ATBHostKeyPolicy(lambda *a: True)
            client = MagicMock()
            client.get_host_keys.return_value = MagicMock()
            barrier.wait(timeout=5)
            policy.missing_host_key(client, host, key)
        except BaseException as exc:  # pragma: no cover - test diagnostic
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert not errors
    raw = kh.read_text(encoding="utf-8")
    assert raw.endswith("\n")
    lines = [line for line in raw.splitlines() if line.strip()]
    assert lines[0] == "existing.example ssh-ed25519 AAAA"
    # 1 existing + 4 unique hosts (no duplicates from concurrent pairs, no glued lines).
    assert len(lines) == 5
    assert len(set(lines)) == 5
    for idx in range(4):
        assert any(line.startswith(f"host-{idx}.example ssh-rsa ") for line in lines)


# ---------------------------------------------------------------------------
# P1-155: WebDAVVFS
# ---------------------------------------------------------------------------


def test_p1_155_webdav_listdir_with_remote_root_filters_self_entry() -> None:
    vfs = WebDAVVFS(VFSURL("webdav", "u", "p", "dav.example.com", 80, "/dav"))
    vfs._connected = True
    mock_client = MagicMock()
    vfs._client = mock_client

    # Server returns PROPFIND href paths rooted at /dav/, including /dav/sub/ itself
    # and a legitimate child directory with the same leaf name (/dav/sub/sub/).
    mock_client.list.return_value = [
        {"name": "sub", "isdir": True, "size": "0", "path": "/dav/sub/"},
        {"name": "sub", "isdir": True, "size": "0", "path": "/dav/sub/sub/"},
        {"name": "note.txt", "isdir": False, "size": "12", "path": "/dav/sub/note.txt"},
    ]

    entries = vfs.listdir("/dav/sub")
    assert [(e.name, e.path, e.is_dir) for e in entries] == [
        ("sub", "/dav/sub/sub/", True),
        ("note.txt", "/dav/sub/note.txt", False),
    ]

    # Root listing under /dav also drops /dav/ self-entry.
    mock_client.list.return_value = [
        {"name": "dav", "isdir": True, "size": "0", "path": "/dav/"},
        {"name": "sub", "isdir": True, "size": "0", "path": "/dav/sub/"},
    ]
    root_entries = vfs.listdir("/dav")
    assert [(e.name, e.path) for e in root_entries] == [("sub", "/dav/sub/")]


def test_p1_155_webdav_verify_ssl_false_propagates_to_session_and_transfers(tmp_path: Path) -> None:
    import sys

    mock_client = MagicMock()
    mock_client.session = MagicMock()
    mock_client.get_url.side_effect = lambda rel: f"https://dav.example.com/{rel}"
    mock_client_cls = MagicMock(return_value=mock_client)
    fake_mod = MagicMock(Client=mock_client_cls)

    with patch.dict(sys.modules, {"webdav3": fake_mod, "webdav3.client": fake_mod}):
        vfs = WebDAVVFS(
            VFSURL("webdavs", "u", "p", "dav.example.com", 443, "/"),
            verify_ssl=False,
        )
        assert vfs.connect() is True
        assert mock_client.verify is False
        assert mock_client.session.verify is False

        resp_get = MagicMock()
        resp_get.status_code = 200
        resp_get.headers = {"Content-Length": "4"}
        resp_get.iter_content.return_value = [b"data"]
        resp_put = MagicMock()
        resp_put.status_code = 201
        mock_client.session.request.side_effect = [resp_get, resp_put]

        dl_file = tmp_path / "dl.bin"
        assert vfs.download("/file.bin", str(dl_file), progress_callback=lambda a, b: None) is True
        assert mock_client.session.request.call_args_list[0].kwargs["verify"] is False

        ul_file = tmp_path / "ul.bin"
        ul_file.write_bytes(b"hello")
        assert vfs.upload(str(ul_file), "/up.bin", progress_callback=lambda a, b: None) is True
        assert mock_client.session.request.call_args_list[1].kwargs["verify"] is False


# ---------------------------------------------------------------------------
# P1-150: SambaMounter
# ---------------------------------------------------------------------------


def test_p1_150_samba_share_prefix_boundary(tmp_path: Path) -> None:
    mount_dir = tmp_path / "mnt"
    mount_dir.mkdir()
    mounter = SambaMounter(VFSURL("smb", "user", "pw", "nas.local", 445, "/data"))
    mounter.local_mount_path = str(mount_dir)
    mounter._connected = True

    assert mounter._get_local_path("/data") == str(mount_dir)
    assert mounter._get_local_path("/data/file.txt") == str(mount_dir / "file.txt")
    # /data_backup must NOT match share 'data' and strip to _backup!
    assert mounter._get_local_path("/data_backup/file.txt") == str(mount_dir / "data_backup" / "file.txt")
    with pytest.raises(ValueError, match="Path traversal"):
        mounter._get_local_path("/data/../../etc/passwd")


def test_p1_150_samba_atomic_progress_download_upload_and_copystat_failure(tmp_path: Path) -> None:
    mount_dir = tmp_path / "mnt"
    local_dir = tmp_path / "local"
    mount_dir.mkdir()
    local_dir.mkdir()

    mounter = SambaMounter(VFSURL("smb", "user", "pw", "nas.local", 445, "/share"))
    mounter.local_mount_path = str(mount_dir)
    mounter._connected = True

    remote_file = mount_dir / "big.bin"
    remote_file.write_bytes(b"NEW-REMOTE-DATA" * 8192)
    existing_local = local_dir / "big.bin"
    existing_local.write_bytes(b"ORIGINAL-LOCAL")

    def _cancel_cb(done: int, total: int) -> None:
        raise VFSTransferCancelledError("stop")

    assert mounter.download("/share/big.bin", str(existing_local), progress_callback=_cancel_cb) is False
    assert mounter.last_error == "Cancelled"
    assert existing_local.read_bytes() == b"ORIGINAL-LOCAL"
    assert [p.name for p in local_dir.iterdir()] == ["big.bin"]

    # Mid-transfer OSError on upload preserves pre-existing remote target.
    local_src = local_dir / "up.bin"
    local_src.write_bytes(b"NEW-LOCAL-DATA" * 8192)
    existing_remote = mount_dir / "up.bin"
    existing_remote.write_bytes(b"ORIGINAL-REMOTE")

    def _boom_cb(done: int, total: int) -> None:
        raise OSError("network dropped")

    assert mounter.upload(str(local_src), "/share/up.bin", progress_callback=_boom_cb) is False
    assert "network dropped" in mounter.last_error
    assert existing_remote.read_bytes() == b"ORIGINAL-REMOTE"
    assert sorted(p.name for p in mount_dir.iterdir()) == ["big.bin", "up.bin"]

    # copystat failure (common on SMB ACLs) must not fail upload or download.
    out_dl = local_dir / "ok_dl.bin"
    with patch.object(shutil, "copystat", side_effect=PermissionError("chmod unsupported on SMB")):
        assert mounter.download("/share/big.bin", str(out_dl)) is True
        assert out_dl.read_bytes() == remote_file.read_bytes()
        assert mounter.upload(str(local_src), "/share/ok_ul.bin", progress_callback=lambda a, b: None) is True
        assert (mount_dir / "ok_ul.bin").read_bytes() == local_src.read_bytes()


def test_p1_150_samba_find_existing_smb_mount_matching(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mount_space = tmp_path / "Share (1)"
    mount_fake_apfs = tmp_path / "smbfs_backup"
    mount_space.mkdir()
    mount_fake_apfs.mkdir()

    mount_stdout = "\n".join([
        f"/dev/disk3s1 on {mount_fake_apfs} (apfs, local, journaled)",
        f"//alice@nas.local/My%20Share on {mount_space} (smbfs, nodev, nosuid, mounted by alice)",
    ])
    fake_proc = subprocess.CompletedProcess(["mount"], 0, stdout=mount_stdout, stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: fake_proc)
    monkeypatch.setattr(os.path, "ismount", lambda p: p in {str(mount_space), str(mount_fake_apfs)})

    # Exact user + URL-encoded share + mount point containing " (" matches.
    alice_mounter = SambaMounter(VFSURL("smb", "alice", "pw", "nas.local", 445, "/My Share"))
    assert alice_mounter._find_existing_smb_mount("nas.local", "My Share") == str(mount_space)

    # Different user must NOT reuse alice's mount.
    bob_mounter = SambaMounter(VFSURL("smb", "bob", "pw", "nas.local", 445, "/My Share"))
    assert bob_mounter._find_existing_smb_mount("nas.local", "My Share") is None

    # Different port must NOT reuse port 445 mount.
    port_mounter = SambaMounter(VFSURL("smb", "alice", "pw", "nas.local", 1445, "/My Share"))
    assert port_mounter._find_existing_smb_mount("nas.local", "My Share") is None

    # Non-smbfs mount containing "smbfs" in mount path must NOT match.
    fake_mounter = SambaMounter(VFSURL("smb", "", "", "nas.local", 445, "/smbfs_backup"))
    assert fake_mounter._find_existing_smb_mount("nas.local", "smbfs_backup") is None


# ---------------------------------------------------------------------------
# P1-154: VFSManager & ATBFTPSFileSystem
# ---------------------------------------------------------------------------


def test_p1_154_ftps_fsspec_applies_encoding_and_passive_mode_on_connect_and_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    VFSManager.reset_instance()
    try:
        monkeypatch.setattr(
            vfs_manager,
            "_resolve_connection_options",
            lambda *a: {"verify_ssl": False, "encoding": "gbk", "passive_mode": False, "timeout": 15},
        )
        with patch("ftplib.FTP_TLS") as mock_ftp_tls_cls:
            ftp_inst = MagicMock()
            mock_ftp_tls_cls.return_value = ftp_inst

            mgr = VFSManager.get_instance()
            fs, clean_path = mgr.get_fs("vfs://ftps://alice:pw@ftps.example.com:990/pub")

            assert isinstance(fs, ATBFTPSFileSystem)
            assert clean_path == "/pub"
            assert mock_ftp_tls_cls.call_args.kwargs["encoding"] == "gbk"
            ctx = mock_ftp_tls_cls.call_args.kwargs["context"]
            assert isinstance(ctx, ssl.SSLContext) and ctx.verify_mode == ssl.CERT_NONE
            assert ftp_inst.prot_p.called
            ftp_inst.set_pasv.assert_called_with(False)
            assert ftp_inst.set_pasv.call_count >= 1

            # Reconnect must preserve encoding, passive_mode, verify_ssl, and PROT P.
            mock_ftp_tls_cls.reset_mock()
            ftp_inst.reset_mock()
            fs._connect()
            assert mock_ftp_tls_cls.call_args.kwargs["encoding"] == "gbk"
            ftp_inst.prot_p.assert_called_once()
            ftp_inst.set_pasv.assert_called_once_with(False)

        # Direct ATBFTPSFileSystem instantiation applies encoding/passive_mode inside _connect().
        with patch("ftplib.FTP_TLS") as mock_ftp_tls_cls:
            ftp_inst = MagicMock()
            mock_ftp_tls_cls.return_value = ftp_inst
            ATBFTPSFileSystem(
                host="direct.example.com",
                port=990,
                username="u",
                password="p",
                encoding="gb18030",
                passive_mode=False,
                skip_instance_cache=True,
            )
            assert mock_ftp_tls_cls.call_args.kwargs["encoding"] == "gb18030"
            ftp_inst.set_pasv.assert_called_once_with(False)
    finally:
        VFSManager.reset_instance()


def test_p1_154_vfs_manager_smb_failure_raises_without_fsspec_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    VFSManager.reset_instance()
    try:
        monkeypatch.setattr(VFSSessionCache, "get_or_connect", lambda uri: None)
        monkeypatch.setattr(VFSSessionCache, "last_error", "mount_smbfs failed")
        with patch("fsspec.filesystem") as mock_fsspec:
            mgr = VFSManager.get_instance()
            with pytest.raises(ConnectionError, match="mount_smbfs failed"):
                mgr.get_fs("vfs://smb://user@nas.local/share/dir")
            mock_fsspec.assert_not_called()
    finally:
        VFSManager.reset_instance()


# ---------------------------------------------------------------------------
# P1-149 + Historical #19: NetworkTransferWorker
# ---------------------------------------------------------------------------


def test_historical_19_confirm_overwrite_false_respects_explicit_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_get = Config.get

    def _fake_get(self, section, key, *args, **kwargs):
        if (section, key) == ("operations", "confirm_overwrite"):
            return False
        return real_get(self, section, key, *args, **kwargs)

    monkeypatch.setattr(Config, "get", _fake_get)

    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    src = src_dir / "item.txt"
    dst = dst_dir / "item.txt"
    src.write_text("new", encoding="utf-8")
    dst.write_text("original", encoding="utf-8")

    # Explicit SKIP must NOT be overridden by confirm_overwrite=False.
    w_skip = NetworkTransferWorker(
        [str(src)], str(dst_dir), options=CopyOptions(conflict_file=ConflictMode.SKIP),
    )
    fin_skip, _ = _run_worker(w_skip)
    assert fin_skip[-1][0] is True
    assert dst.read_text(encoding="utf-8") == "original"

    # Explicit RENAME_COPIED must rename rather than overwrite.
    w_ren = NetworkTransferWorker(
        [str(src)], str(dst_dir), options=CopyOptions(conflict_file=ConflictMode.RENAME_COPIED),
    )
    fin_ren, _ = _run_worker(w_ren)
    assert fin_ren[-1][0] is True
    assert dst.read_text(encoding="utf-8") == "original"
    assert (dst_dir / "item (1).txt").read_text(encoding="utf-8") == "new"

    # Explicit ASK must still prompt even when confirm_overwrite=False.
    w_ask = NetworkTransferWorker(
        [str(src)], str(dst_dir), options=CopyOptions(conflict_file=ConflictMode.ASK),
    )
    fin_ask, conflicts = _run_worker(w_ask, answer="skip")
    assert fin_ask[-1][0] is True
    assert len(conflicts) == 1
    assert dst.read_text(encoding="utf-8") == "original"

    # VFS -> Local with explicit SKIP also respected when confirm_overwrite=False.
    vfs = _InMemoryTreeVFS()
    vfs.add_dir("/remote")
    vfs.add_file("/remote/item.txt", b"remote-new")
    with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs):
        w_vfs_skip = NetworkTransferWorker(
            ["vfs://sftp://u@h/remote/item.txt"],
            str(dst_dir),
            options=CopyOptions(conflict_file=ConflictMode.SKIP),
        )
        fin_vfs, _ = _run_worker(w_vfs_skip)
    assert fin_vfs[-1][0] is True
    assert dst.read_text(encoding="utf-8") == "original"

    # Default options=None with confirm_overwrite=False still overwrites.
    w_default = NetworkTransferWorker([str(src)], str(dst_dir))
    fin_def, _ = _run_worker(w_default)
    assert fin_def[-1][0] is True
    assert dst.read_text(encoding="utf-8") == "new"


def test_p1_149_skipped_files_not_counted_as_copied(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()

    (src_dir / "skip_me.txt").write_bytes(b"A" * 50)
    (src_dir / "copy_me.txt").write_bytes(b"B" * 20)
    (dst_dir / "skip_me.txt").write_bytes(b"EXISTING")

    # 1. Local -> Local (1 skipped, 1 copied)
    w_local = NetworkTransferWorker(
        [str(src_dir / "skip_me.txt"), str(src_dir / "copy_me.txt")],
        str(dst_dir),
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
    )
    fin_local, _ = _run_worker(w_local)
    assert fin_local[-1] == (True, "Copied 1 item(s)")
    assert w_local._files_copied == 1
    assert w_local._skipped_count == 1
    assert w_local._bytes_copied == 20
    assert w_local._total_files == 1
    assert w_local._total_bytes == 20

    # 2. VFS -> Local (all skipped)
    vfs = _InMemoryTreeVFS()
    vfs.add_dir("/remote")
    vfs.add_file("/remote/skip_me.txt", b"REMOTE" * 10)
    with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs):
        w_dl = NetworkTransferWorker(
            ["vfs://sftp://u@h/remote/skip_me.txt"],
            str(dst_dir),
            options=CopyOptions(conflict_file=ConflictMode.SKIP),
        )
        fin_dl, _ = _run_worker(w_dl)
    assert fin_dl[-1] == (True, "Copied 0 item(s)")
    assert w_dl._files_copied == 0
    assert w_dl._skipped_count == 1
    assert w_dl._bytes_copied == 0

    # 3. Local -> VFS (all skipped)
    with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs):
        w_ul = NetworkTransferWorker(
            [str(src_dir / "skip_me.txt")],
            "vfs://sftp://u@h/remote",
            options=CopyOptions(conflict_file=ConflictMode.SKIP),
        )
        fin_ul, _ = _run_worker(w_ul)
    assert fin_ul[-1] == (True, "Copied 0 item(s)")
    assert w_ul._files_copied == 0
    assert w_ul._skipped_count == 1

    # 4. Same-VFS move (all skipped)
    vfs.add_dir("/other")
    vfs.add_file("/other/skip_me.txt", b"NEW" * 5)
    with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs):
        w_mv = NetworkTransferWorker(
            ["vfs://sftp://u@h/other/skip_me.txt"],
            "vfs://sftp://u@h/remote",
            move=True,
            options=CopyOptions(conflict_file=ConflictMode.SKIP),
        )
        fin_mv, _ = _run_worker(w_mv)
    assert fin_mv[-1] == (True, "Moved 0 item(s)")
    assert w_mv._files_copied == 0
    assert w_mv._skipped_count == 1
    assert "/other/skip_me.txt" in vfs.files

    # 5. Local -> Local symlink skip
    target_sym = tmp_path / "sym_target.txt"
    target_sym.write_text("sym", encoding="utf-8")
    src_link = src_dir / "link_skip.txt"
    src_link.symlink_to(target_sym)
    (dst_dir / "link_skip.txt").write_text("existing-dest", encoding="utf-8")
    w_sym = NetworkTransferWorker(
        [str(src_link)],
        str(dst_dir),
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
    )
    fin_sym, _ = _run_worker(w_sym)
    assert fin_sym[-1] == (True, "Copied 0 item(s)")
    assert w_sym._files_copied == 0
    assert w_sym._skipped_count == 1
    assert w_sym._bytes_copied == 0

    # 6. Cross-VFS copy skip
    dst_vfs = _InMemoryTreeVFS()
    dst_vfs.add_dir("/remote")
    dst_vfs.add_file("/remote/skip_me.txt", b"KEEP")
    w_vv = NetworkTransferWorker([], str(dst_dir), options=CopyOptions(conflict_file=ConflictMode.SKIP))
    w_vv._errors = []
    w_vv._always_overwrite = False
    w_vv._always_skip = True
    assert w_vv._copy_or_move_vfs_to_vfs_recursive(vfs, "/remote/skip_me.txt", dst_vfs, "/remote/skip_me.txt", False) is False
    assert w_vv._files_copied == 0
    assert w_vv._skipped_count == 1
    assert dst_vfs.files["/remote/skip_me.txt"] == b"KEEP"


def test_p1_149_local_move_reports_rmdir_error_when_all_children_moved(tmp_path: Path) -> None:
    src_folder = tmp_path / "folder"
    src_folder.mkdir()
    (src_folder / "a.txt").write_text("alpha", encoding="utf-8")
    dst_dir = tmp_path / "dst"
    dst_dir.mkdir()

    real_rmdir = os.rmdir

    def _fail_rmdir(path: str) -> None:
        if os.path.abspath(path) == os.path.abspath(src_folder):
            raise PermissionError("busy directory")
        real_rmdir(path)

    with patch("atbcmder.vfs.network_transfer.os.rmdir", side_effect=_fail_rmdir):
        worker = NetworkTransferWorker(
            [str(src_folder)],
            str(dst_dir),
            move=True,
            options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
        )
        fin, _ = _run_worker(worker)

    assert fin[-1][0] is False
    assert any("busy directory" in err for err in worker._errors)

    # When a child is skipped, source folder keeps the skipped file and rmdir is NOT attempted.
    src_partial = tmp_path / "partial"
    src_partial.mkdir()
    (src_partial / "keep.txt").write_text("keep", encoding="utf-8")
    (dst_dir / "partial").mkdir()
    (dst_dir / "partial" / "keep.txt").write_text("existing", encoding="utf-8")
    w_skip = NetworkTransferWorker(
        [str(src_partial)],
        str(dst_dir),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
    )
    fin_skip, _ = _run_worker(w_skip)
    assert fin_skip[-1][0] is True
    assert (src_partial / "keep.txt").exists()
    assert w_skip._errors == []


def test_p1_149_same_vfs_move_avoids_post_rename_recursive_scan() -> None:
    vfs = _InMemoryTreeVFS()
    vfs.add_dir("/src_tree")
    vfs.add_dir("/src_tree/sub")
    vfs.add_dir("/dest")
    expected_bytes = 0
    for i in range(6):
        payload = f"payload-{i}".encode("utf-8")
        vfs.add_file(f"/src_tree/f{i}.txt", payload)
        vfs.add_file(f"/src_tree/sub/g{i}.txt", payload)
        expected_bytes += 2 * len(payload)

    with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs):
        worker = NetworkTransferWorker(
            ["vfs://sftp://u@h/src_tree"],
            "vfs://sftp://u@h/dest",
            move=True,
            options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
        )
        fin, _ = _run_worker(worker)

    assert fin[-1] == (True, "Moved 12 item(s)")
    assert worker._files_copied == 12
    assert worker._bytes_copied == expected_bytes

    rename_idx = next(i for i, (op, _) in enumerate(vfs.calls) if op == "rename")
    post_rename_calls = vfs.calls[rename_idx + 1:]
    assert post_rename_calls == []
