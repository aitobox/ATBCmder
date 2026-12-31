"""FTP transfers against servers without ``REST`` support.

Regression for #411: an Android FTP server listed fine, but every copy failed with
``502 Command not recognized`` because fsspec sends ``REST 0`` before the first block of
every download and upload. Regression for #415: after the server dropped an idle control
connection (an Android phone whose screen turned off), nothing reconnected. The tests run a
small in-process FTP server whose ``REST`` reply is configurable and which can drop its
connections, so the real ftplib/fsspec command stream is exercised.
"""

from __future__ import annotations

import ftplib
import os
import ssl
import threading
from collections.abc import Iterator
from pathlib import Path

import fsspec
import pytest
from fsspec.implementations.local import LocalFileSystem
from PySide6.QtCore import Qt

from atbcmder.core.stream_copy_worker import CancelledError, StreamCopyWorker, stream_copy_file
from atbcmder.vfs import vfs_manager  # noqa: F401  (registers ATBFTPFileSystem for ftp://)
from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem
from atbcmder.vfs.ftps_fsspec import ATBFTPSFileSystem
from atbcmder.vfs.vfs_manager import VFSManager
from tests.vfs._helpers import MiniFTPServer, ftp_server, self_signed_tls

PAYLOAD = bytes(range(256)) * 1200  # 300 KiB: several 64 KiB fsspec blocks


@pytest.fixture
def no_rest() -> Iterator[MiniFTPServer]:
    """A server that answers REST with 502, like the one in #411."""
    yield from ftp_server("502")


@pytest.fixture
def with_rest() -> Iterator[MiniFTPServer]:
    yield from ftp_server("350")


def _fs(srv: MiniFTPServer) -> ATBFTPFileSystem:
    fs = fsspec.filesystem(
        "ftp", host="127.0.0.1", port=srv.port, username="u", password="p",
        skip_instance_cache=True,
    )
    assert isinstance(fs, ATBFTPFileSystem)
    return fs


# ── registration ───────────────────────────────────────────────────────────

def test_ftp_protocol_resolves_to_hardened_class() -> None:
    assert fsspec.get_filesystem_class("ftp") is ATBFTPFileSystem
    assert issubclass(ATBFTPSFileSystem, ATBFTPFileSystem)


# ── server without REST (the #411 case) ────────────────────────────────────

def test_read_whole_file_without_rest(no_rest: MiniFTPServer) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    with fs.open("/a.bin", "rb") as f:
        assert f.read() == PAYLOAD
    assert "REST 0" not in no_rest.commands


def test_seek_without_rest_spools_once(no_rest: MiniFTPServer) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    with fs.open("/a.bin", "rb") as f:
        f.seek(200_000)
        assert f.read(1000) == PAYLOAD[200_000:201_000]
        f.seek(70_000)
        assert f.read(10) == PAYLOAD[70_000:70_010]
    # One probe, one whole-file RETR for every mid-file range.
    assert no_rest.sent("REST") == ["REST 1"]
    assert len(no_rest.sent("RETR")) == 1


def test_write_without_rest_appends(no_rest: MiniFTPServer) -> None:
    fs = _fs(no_rest)
    with fs.open("/up.bin", "wb") as f:
        for i in range(0, len(PAYLOAD), 100_000):
            f.write(PAYLOAD[i:i + 100_000])
    assert no_rest.files["/up.bin"] == PAYLOAD
    assert "REST 0" not in no_rest.commands
    assert no_rest.sent("APPE")


def test_cat_file_without_rest(no_rest: MiniFTPServer) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    assert fs.cat_file("/a.bin") == PAYLOAD
    assert fs.cat_file("/a.bin", start=1000) == PAYLOAD[1000:]
    assert "REST 0" not in no_rest.commands


def test_partial_read_survives_server_hanging_up_on_abort(no_rest: MiniFTPServer) -> None:
    """The first block of a larger file ends with ABOR; a server that hangs up then must not fail the read."""
    no_rest.files["/a.bin"] = PAYLOAD
    no_rest.hang_up_on_abort = True
    fs = _fs(no_rest)
    with fs.open("/a.bin", "rb") as f:
        assert f.read(1000) == PAYLOAD[:1000]
    assert len(no_rest.sent("RETR")) == 1  # the block was kept, not fetched again
    no_rest.hang_up_on_abort = False
    assert [e["name"] for e in fs.ls("/")] == ["/a.bin"]  # and the connection was replaced


def test_superfluous_rest_reply_counts_as_unsupported() -> None:
    """A 202 reply means the server ignored REST; resuming there would corrupt data."""
    for srv in ftp_server("202"):
        srv.files["/a.bin"] = PAYLOAD
        fs = _fs(srv)
        assert fs.supports_rest() is False
        with fs.open("/a.bin", "rb") as f:
            f.seek(150_000)
            assert f.read(500) == PAYLOAD[150_000:150_500]


# ── server with REST keeps ranged transfers ────────────────────────────────

def test_rest_server_reads_ranges_without_rest_zero(with_rest: MiniFTPServer) -> None:
    with_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(with_rest)
    assert fs.supports_rest() is True
    with fs.open("/a.bin", "rb") as f:
        f.seek(250_000)
        assert f.read(1000) == PAYLOAD[250_000:251_000]
    assert "REST 250000" in with_rest.commands
    assert with_rest.sent("REST 0") == ["REST 0"]  # only the probe's reset


def test_rest_server_writes_chunks_with_rest(with_rest: MiniFTPServer) -> None:
    fs = _fs(with_rest)
    with fs.open("/up.bin", "wb") as f:
        for i in range(0, len(PAYLOAD), 100_000):
            f.write(PAYLOAD[i:i + 100_000])
    assert with_rest.files["/up.bin"] == PAYLOAD
    assert not with_rest.sent("APPE")


# ── panel copies (stream_copy_file) ────────────────────────────────────────

def test_copy_ftp_to_local_is_one_plain_retr(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    progress: list[int] = []
    dst = tmp_path / "a.bin"
    stream_copy_file(fs, "/a.bin", LocalFileSystem(), str(dst), progress_callback=progress.append)
    assert dst.read_bytes() == PAYLOAD
    assert sum(progress) == len(PAYLOAD)
    assert len(progress) > 1  # reported per block, not once at the end
    assert not no_rest.sent("REST")
    assert len(no_rest.sent("RETR")) == 1


def test_copy_local_to_ftp_is_one_plain_stor(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    src = tmp_path / "up.bin"
    src.write_bytes(PAYLOAD)
    fs = _fs(no_rest)
    progress: list[int] = []
    stream_copy_file(LocalFileSystem(), str(src), fs, "/up.bin", progress_callback=progress.append)
    assert no_rest.files["/up.bin"] == PAYLOAD
    assert sum(progress) == len(PAYLOAD)
    assert not no_rest.sent("REST")
    assert len(no_rest.sent("STOR")) == 1
    assert fs.info("/up.bin")["size"] == len(PAYLOAD)  # listing cache was invalidated


def test_cancelled_download_keeps_connection_usable(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)

    def cancel(_n: int) -> None:
        raise CancelledError()

    dst = tmp_path / "a.bin"
    with pytest.raises(CancelledError):
        stream_copy_file(fs, "/a.bin", LocalFileSystem(), str(dst), progress_callback=cancel)
    assert not dst.exists()
    assert os.listdir(tmp_path) == []  # no staging leftovers
    # The interrupted transfer left a reply pending; the connection was reset.
    fs.invalidate_cache()
    assert [e["name"] for e in fs.ls("/", detail=True)] == ["/a.bin"]


def test_missing_remote_file_raises_reply_error(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    fs = _fs(no_rest)
    with pytest.raises(Exception, match="550"):
        fs.download_file("/missing.bin", str(tmp_path / "x.bin"))
    no_rest.files["/a.bin"] = b"ok"
    assert fs.cat_file("/a.bin") == b"ok"  # control connection still in sync


# ── server dropped the control connection (#415) ───────────────────────────

# How the drop shows: the socket closes while idle (with or without a 421 goodbye), or the
# client only finds out from the reply to its next command (EOF or 421).
DROPS = ["idle", "idle-421", "next", "next-421"]
GOODBYE = "421 Idle timeout, closing control connection"


def _drop(srv: MiniFTPServer, how: str) -> None:
    reply = GOODBYE if how.endswith("-421") else ""
    if how.startswith("idle"):
        srv.drop_idle(reply)
    else:
        srv.drop_on_next_command(reply)


@pytest.mark.parametrize("how", DROPS)
@pytest.mark.parametrize("folder", ["/", "/d"])
def test_listing_reconnects_after_drop(no_rest: MiniFTPServer, how: str, folder: str) -> None:
    no_rest.files["/a.bin"] = b"a"
    no_rest.files["/d/b.bin"] = b"b"
    fs = _fs(no_rest)
    expected = fs.ls(folder, detail=False)
    assert expected
    _drop(no_rest, how)
    fs.invalidate_cache()
    # fsspec turns a 421 into an empty listing unless it is recognised as a drop.
    assert fs.ls(folder, detail=False) == expected
    assert len(no_rest.sent("USER")) == 2


@pytest.mark.parametrize("how", DROPS)
def test_download_after_drop(no_rest: MiniFTPServer, tmp_path: Path, how: str) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    _drop(no_rest, how)
    dst = tmp_path / "a.bin"
    fs.download_file("/a.bin", str(dst))
    assert dst.read_bytes() == PAYLOAD
    assert len(no_rest.sent("RETR")) == 1
    assert len(no_rest.sent("USER")) == 2


@pytest.mark.parametrize("how", DROPS)
def test_upload_after_drop(no_rest: MiniFTPServer, tmp_path: Path, how: str) -> None:
    src = tmp_path / "up.bin"
    src.write_bytes(PAYLOAD)
    fs = _fs(no_rest)
    _drop(no_rest, how)
    fs.upload_file(str(src), "/up.bin")
    assert no_rest.files["/up.bin"] == PAYLOAD
    assert len(no_rest.sent("STOR")) == 1
    assert len(no_rest.sent("USER")) == 2


def _read_via_open(fs: ATBFTPFileSystem) -> None:
    with fs.open("/a.bin", "rb") as f:
        f.seek(100_000)
        assert f.read(10) == PAYLOAD[100_000:100_010]


def _write_via_open(fs: ATBFTPFileSystem) -> None:
    with fs.open("/up.bin", "wb") as f:
        f.write(PAYLOAD)


def _cat(fs: ATBFTPFileSystem) -> None:
    assert fs.cat_file("/a.bin") == PAYLOAD


def _delete(fs: ATBFTPFileSystem) -> None:
    fs.rm_file("/a.bin")


@pytest.mark.parametrize("how", DROPS)
@pytest.mark.parametrize("op", [_read_via_open, _write_via_open, _cat, _delete])
def test_file_operations_after_drop(no_rest: MiniFTPServer, how: str, op) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    _drop(no_rest, how)
    op(fs)
    assert len(no_rest.sent("USER")) == 2
    if op is _write_via_open:
        assert no_rest.files["/up.bin"] == PAYLOAD
    if op is _delete:
        assert "/a.bin" not in no_rest.files


def test_partial_download_is_not_retried(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    no_rest.drop_mid_transfer = True
    with pytest.raises((EOFError, OSError)):
        fs.download_file("/a.bin", str(tmp_path / "a.bin"))
    assert len(no_rest.sent("RETR")) == 1
    # The broken connection was replaced, so the panel keeps working.
    no_rest.drop_mid_transfer = False
    assert [e["name"] for e in fs.ls("/")] == ["/a.bin"]


def test_partial_upload_is_not_retried(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    src = tmp_path / "up.bin"
    src.write_bytes(PAYLOAD)
    fs = _fs(no_rest)
    no_rest.drop_mid_transfer = True
    with pytest.raises((EOFError, OSError)):
        fs.upload_file(str(src), "/up.bin")
    assert len(no_rest.sent("STOR")) == 1
    assert no_rest.files["/up.bin"] != PAYLOAD  # partial: a retry would have rewritten it


def test_error_reply_is_not_retried(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    fs = _fs(no_rest)
    with pytest.raises(ftplib.error_perm, match="550"):
        fs.download_file("/missing.bin", str(tmp_path / "x.bin"))
    assert len(no_rest.sent("RETR")) == 1
    assert len(no_rest.sent("USER")) == 1


@pytest.mark.parametrize("how", ["idle", "next"])
def test_failed_reconnect_raises_its_own_error(no_rest: MiniFTPServer, how: str) -> None:
    fs = _fs(no_rest)
    no_rest.reject_logins = True
    _drop(no_rest, how)
    with pytest.raises(ftplib.error_perm, match="530"):
        fs.ls("/")


# ── several threads on one server ───────────────────────────────────────────

def _in_thread(fn, errors: list[BaseException]) -> threading.Thread:
    def run() -> None:
        try:
            fn()
        except BaseException as exc:  # reported by the test
            errors.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def test_listing_during_download_does_not_interleave(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    """A panel listing while a worker downloads on the same filesystem waits for its turn.

    ftplib is not thread-safe: a listing sent while the download waits for its final reply
    puts two commands on one control connection, and each thread may read the other's reply.
    """
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    fs.invalidate_cache()
    no_rest.hold_retr()
    errors: list[BaseException] = []
    dst = tmp_path / "a.bin"
    download = _in_thread(lambda: fs.download_file("/a.bin", str(dst)), errors)
    assert no_rest.retr_started.wait(5)
    listing: list[list[str]] = []
    lister = _in_thread(lambda: listing.append([e["name"] for e in fs.ls("/")]), errors)
    lister.join(0.3)  # time for a racing listing to put its command on the busy connection
    no_rest.release_retr()
    download.join(10)
    lister.join(10)
    assert not download.is_alive() and not lister.is_alive()
    assert errors == []
    assert no_rest.interleaved == []
    assert listing == [["/a.bin"]]
    assert dst.read_bytes() == PAYLOAD


def _copy_worker(monkeypatch: pytest.MonkeyPatch, fs: ATBFTPFileSystem, dest: Path) -> StreamCopyWorker:
    """A worker copying ``/a.bin`` from ``fs`` (as ``ftp://srv/a.bin``) into ``dest``."""

    def get_fs(_self: VFSManager, url: str, **_kwargs: object) -> tuple[object, str]:
        if url.startswith("ftp://srv"):
            return fs, url[len("ftp://srv"):]
        return LocalFileSystem(), url

    # Patch the class, not the shared VFSManager instance: undoing an instance patch
    # leaves the original bound method behind as an instance attribute, which then
    # hides every later class-level patch of get_fs in the same test process.
    monkeypatch.setattr(VFSManager, "get_fs", get_fs)
    monkeypatch.setattr(VFSManager, "close_archives_backed_by", lambda _self, _url: None)
    return StreamCopyWorker(["ftp://srv/a.bin"], str(dest))


def test_listing_does_not_wait_behind_a_copy(
    no_rest: MiniFTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The copy runs on its own connection, so the panel lists the folder mid-download."""
    no_rest.files["/a.bin"] = PAYLOAD
    fs = _fs(no_rest)
    worker = _copy_worker(monkeypatch, fs, tmp_path)
    results: list[bool] = []
    # Direct: the worker runs on a plain thread, with no event loop to deliver queued signals.
    worker.operation_completed.connect(lambda ok, _msg: results.append(ok), Qt.ConnectionType.DirectConnection)
    no_rest.hold_retr()
    errors: list[BaseException] = []
    copy = _in_thread(worker.run, errors)
    assert no_rest.retr_started.wait(5)
    fs.invalidate_cache()
    listing: list[list[str]] = []
    lister = _in_thread(lambda: listing.append([e["name"] for e in fs.ls("/")]), errors)
    lister.join(5)
    listed_mid_copy = not lister.is_alive() and copy.is_alive()
    no_rest.release_retr()
    copy.join(10)
    assert listed_mid_copy
    assert errors == []
    assert results == [True]
    assert listing == [["/a.bin"]]
    assert (tmp_path / "a.bin").read_bytes() == PAYLOAD
    assert len(no_rest.sent("USER")) == 2
    assert no_rest.sent("QUIT") == ["QUIT"]  # the copy's connection was closed at the end
    assert [e["name"] for e in fs.ls("/")] == ["/a.bin"]  # the panel's connection is untouched


def test_copy_uses_the_shared_connection_when_a_second_login_is_refused(
    no_rest: MiniFTPServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_rest.files["/a.bin"] = PAYLOAD
    no_rest.max_sessions = 1  # many phone FTP apps allow one connection per client
    fs = _fs(no_rest)
    worker = _copy_worker(monkeypatch, fs, tmp_path)
    results: list[bool] = []
    worker.operation_completed.connect(lambda ok, _msg: results.append(ok))
    worker.run()
    assert results == [True]
    assert (tmp_path / "a.bin").read_bytes() == PAYLOAD
    assert len(no_rest.sent("USER")) == 1
    assert not no_rest.sent("QUIT")  # the panel's connection stays open
    assert [e["name"] for e in fs.ls("/")] == ["/a.bin"]


def test_background_connection_keeps_settings_and_listing_cache(no_rest: MiniFTPServer, tmp_path: Path) -> None:
    no_rest.files["/a.bin"] = b"a"
    src = tmp_path / "up.bin"
    src.write_bytes(b"up")
    fs = _fs(no_rest)
    assert [e["name"] for e in fs.ls("/")] == ["/a.bin"]
    fs._custom_encoding = "cp1251"  # type: ignore[attr-defined]  # set by VFSManager.get_fs
    own = fs.open_background_connection()
    try:
        assert own != fs and own.ftp is not fs.ftp
        assert hash(own) != hash(fs)
        assert own.ftp.encoding == "cp1251"
        assert own.dircache is fs.dircache  # what the copy changes shows up in the panel
        own.upload_file(str(src), "/up.bin")
        assert [e["name"] for e in fs.ls("/")] == ["/a.bin", "/up.bin"]
    finally:
        own.logout()


# ── FTPS ───────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def server_tls(tmp_path_factory: pytest.TempPathFactory) -> ssl.SSLContext:
    return self_signed_tls(tmp_path_factory.mktemp("ftps"))


@pytest.fixture
def ftps_server(server_tls: ssl.SSLContext) -> Iterator[MiniFTPServer]:
    yield from ftp_server("502", server_tls)


@pytest.mark.parametrize("how", ["idle", "next", "next-421"])
def test_ftps_reconnect_keeps_data_channel_protected(
    ftps_server: MiniFTPServer, tmp_path: Path, how: str,
) -> None:
    ftps_server.files["/a.bin"] = PAYLOAD
    fs = ATBFTPSFileSystem(
        host="127.0.0.1", port=ftps_server.port, username="u", password="p",
        verify_ssl=False, skip_instance_cache=True,
    )
    prot_before = len(ftps_server.sent("PROT P"))
    _drop(ftps_server, how)
    dst = tmp_path / "a.bin"
    fs.download_file("/a.bin", str(dst))
    assert dst.read_bytes() == PAYLOAD
    assert ftps_server.sent("AUTH") == ["AUTH TLS", "AUTH TLS"]
    assert len(ftps_server.sent("PROT P")) == prot_before + 1
    assert ftps_server.protected == ["RETR"]  # the transfer after the reconnect ran over TLS
