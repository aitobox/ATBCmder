"""FTP transfers against servers without ``REST`` support.

Regression for #411: an Android FTP server listed fine, but every copy failed with
``502 Command not recognized`` because fsspec sends ``REST 0`` before the first block of
every download and upload. Regression for #415: after the server dropped an idle control
connection (an Android phone whose screen turned off), nothing reconnected. The tests run a
small in-process FTP server whose ``REST`` reply is configurable and which can drop its
connections, so the real ftplib/fsspec command stream is exercised.
"""

from __future__ import annotations

import datetime
import ftplib
import os
import select
import socket
import socketserver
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

PAYLOAD = bytes(range(256)) * 1200  # 300 KiB: several 64 KiB fsspec blocks


class _Handler(socketserver.StreamRequestHandler):
    """One control connection: just enough RFC 959 (and RFC 4217 AUTH TLS) for ftplib and fsspec."""

    def setup(self) -> None:
        # ftplib.abort() sends ABOR as urgent data; keep that byte in the normal stream.
        self.request.setsockopt(socket.SOL_SOCKET, socket.SO_OOBINLINE, 1)
        super().setup()
        self.prot_p = False

    def _reply(self, text: str) -> None:
        self.request.sendall(f"{text}\r\n".encode("latin-1"))

    def _accept(self, pasv: socket.socket | None) -> socket.socket:
        assert pasv is not None, "transfer without PASV"
        pasv.settimeout(5)
        conn, _ = pasv.accept()
        pasv.close()
        return conn

    def _protect(self, conn: socket.socket, verb: str) -> socket.socket:
        """After the 150 reply: TLS on the data channel when the client asked for PROT P."""
        srv: MiniFTPServer = self.server.ftpd  # type: ignore[attr-defined]
        if not self.prot_p:
            return conn
        assert srv.tls is not None
        srv.protected.append(verb)
        return srv.tls.wrap_socket(conn, server_side=True)

    @staticmethod
    def _close_data(conn: socket.socket) -> None:
        if isinstance(conn, ssl.SSLSocket):
            try:
                conn = conn.unwrap()  # exchange close_notify, as ftplib does
            except (OSError, ValueError):
                pass
        conn.close()

    def handle(self) -> None:
        srv: MiniFTPServer = self.server.ftpd  # type: ignore[attr-defined]
        srv.sessions.append(self)
        try:
            self._serve(srv)
        finally:
            srv.sessions.remove(self)
            if isinstance(self.request, ssl.SSLSocket):
                self.request.close()

    def _serve(self, srv: MiniFTPServer) -> None:
        if srv.max_sessions and len(srv.sessions) > srv.max_sessions:
            self._reply("421 Too many connections from this address")
            return
        self._reply("220 mini ftpd")
        rest = 0
        pasv: socket.socket | None = None
        while True:
            try:
                raw = self.rfile.readline()
            except (OSError, ValueError):
                return  # dropped by drop_idle()
            if not raw:
                return
            line = raw.decode("latin-1").strip("\r\n").lstrip("\xff\xf4\xf2")
            cmd, _, arg = line.partition(" ")
            cmd = cmd.upper()
            srv.commands.append(line)
            if srv.drop_next_reply is not None:
                # The connection died while idle; the client finds out on its next command.
                reply, srv.drop_next_reply = srv.drop_next_reply, None
                if reply:
                    self._reply(reply)
                return
            if cmd == "AUTH" and srv.tls is not None:
                self._reply("234 AUTH TLS successful")
                self.request = srv.tls.wrap_socket(self.request, server_side=True)
                self.rfile = self.request.makefile("rb")
            elif cmd == "PBSZ" and srv.tls is not None:
                self._reply("200 PBSZ=0")
            elif cmd == "PROT" and srv.tls is not None:
                self.prot_p = arg.upper() == "P"
                self._reply("200 Protection level set")
            elif cmd == "USER":
                self._reply("331 Password required")
            elif cmd == "PASS":
                self._reply("530 Login incorrect" if srv.reject_logins else "230 Logged in")
            elif cmd in ("TYPE", "MODE", "STRU", "NOOP"):
                self._reply("200 OK")
            elif cmd == "PWD":
                self._reply('257 "/"')
            elif cmd == "QUIT":
                self._reply("221 Bye")
                return
            elif cmd == "PASV":
                pasv = socket.create_server(("127.0.0.1", 0))
                port = pasv.getsockname()[1]
                self._reply(f"227 Entering Passive Mode (127,0,0,1,{port >> 8},{port & 255})")
            elif cmd == "REST":
                if srv.rest_reply == "350":
                    rest = int(arg)
                    self._reply(f"350 Restarting at {rest}")
                elif srv.rest_reply == "202":
                    self._reply("202 Command not implemented, superfluous at this site")
                else:
                    self._reply("502 Command not recognized")
            elif cmd == "RETR":
                data = srv.files.get(arg)
                if data is None:
                    self._reply("550 No such file")
                    continue
                conn = self._accept(pasv)
                pasv = None
                self._reply("150 Opening data connection")
                conn = self._protect(conn, cmd)
                if srv.drop_mid_transfer:
                    # Half the file, then the server goes away: data and control connection.
                    conn.sendall(data[rest:][: len(data) // 2])
                    conn.close()
                    return
                try:
                    body = data[rest:]
                    if srv.retr_gate is not None:
                        # Half the file, then wait: a slow download still in progress.
                        conn.sendall(body[: len(body) // 2])
                        body = body[len(body) // 2 :]
                        srv.retr_started.set()
                        srv.retr_gate.wait(10)
                    conn.sendall(body)
                    ok = True
                except OSError:
                    ok = False
                if select.select([self.request], [], [], 0)[0]:
                    srv.interleaved.append(line)  # a command arrived before this transfer's reply
                self._close_data(conn)
                rest = 0
                self._reply("226 Transfer complete" if ok else "426 Transfer aborted")
            elif cmd in ("STOR", "APPE"):
                conn = self._accept(pasv)
                pasv = None
                self._reply("150 Ready to receive")
                conn = self._protect(conn, cmd)
                chunks = []
                while chunk := conn.recv(65536):
                    chunks.append(chunk)
                    if srv.drop_mid_transfer:
                        break
                body = b"".join(chunks)
                old = srv.files.get(arg, b"")
                if cmd == "APPE":
                    srv.files[arg] = old + body
                else:
                    srv.files[arg] = old[:rest] + body if rest else body
                if srv.drop_mid_transfer:
                    conn.close()
                    return
                self._close_data(conn)
                rest = 0
                self._reply("226 Transfer complete")
            elif cmd == "LIST":
                conn = self._accept(pasv)
                pasv = None
                self._reply("150 Listing")
                conn = self._protect(conn, cmd)
                folder = (arg or "/").rstrip("/") or "/"
                lines = [
                    f"-rw-r--r-- 1 owner group {len(body)} Jan 01 00:00 {path.rsplit('/', 1)[1]}\r\n"
                    for path, body in sorted(srv.files.items())
                    if (path.rsplit("/", 1)[0] or "/") == folder
                ]
                conn.sendall("".join(lines).encode("latin-1"))
                self._close_data(conn)
                self._reply("226 Listing complete")
            elif cmd == "ABOR" and srv.hang_up_on_abort:
                return  # some servers close the control connection instead of answering ABOR
            elif cmd == "DELE":
                self._reply("250 Deleted" if srv.files.pop(arg, None) is not None else "550 No such file")
            else:
                # MLSD, MLST, SIZE, ABOR, EPSV ...: unknown to minimal Android servers.
                self._reply("502 Command not recognized")


class MiniFTPServer:
    """Threaded loopback FTP server with an in-memory file store."""

    def __init__(self, rest_reply: str, tls: ssl.SSLContext | None = None) -> None:
        self.rest_reply = rest_reply
        self.tls = tls  # server context: enables AUTH TLS, PBSZ and PROT
        self.files: dict[str, bytes] = {}
        self.commands: list[str] = []
        self.sessions: list[_Handler] = []
        self.protected: list[str] = []  # transfer verbs whose data channel was TLS
        self.drop_next_reply: str | None = None
        self.drop_mid_transfer = False
        self.hang_up_on_abort = False
        self.reject_logins = False
        self.max_sessions = 0  # refuse logins beyond this many connections; 0 = no limit
        self.retr_gate: threading.Event | None = None  # set by hold_retr()
        self.retr_started = threading.Event()
        self.interleaved: list[str] = []  # transfers during which another command arrived
        self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Handler)
        self._server.daemon_threads = True
        self._server.ftpd = self  # type: ignore[attr-defined]
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def sent(self, verb: str) -> list[str]:
        return [c for c in self.commands if c.upper().startswith(verb)]

    def drop_idle(self, reply: str | None = None) -> None:
        """Close every control connection now, as an idle timeout or a sleeping phone does.

        ``reply`` (plain FTP only) is sent first, like the ``421`` of servers that say goodbye.
        """
        for session in list(self.sessions):
            if reply:
                session._reply(reply)
            # The plain-socket shutdown, so a TLS session is cut without a close_notify.
            socket.socket.shutdown(session.request, socket.SHUT_RDWR)

    def drop_on_next_command(self, reply: str = "") -> None:
        """Close the control connection when the next command arrives, answering ``reply`` if given.

        This is a connection that died without the client noticing (no FIN seen while idle).
        """
        self.drop_next_reply = reply

    def hold_retr(self) -> None:
        """Make each RETR send half the file and wait for :meth:`release_retr` (``retr_started`` is set)."""
        self.retr_gate = threading.Event()

    def release_retr(self) -> None:
        assert self.retr_gate is not None
        self.retr_gate.set()


def _server(rest_reply: str, tls: ssl.SSLContext | None = None) -> Iterator[MiniFTPServer]:
    srv = MiniFTPServer(rest_reply, tls)
    try:
        yield srv
    finally:
        srv.close()


@pytest.fixture
def no_rest() -> Iterator[MiniFTPServer]:
    """A server that answers REST with 502, like the one in #411."""
    yield from _server("502")


@pytest.fixture
def with_rest() -> Iterator[MiniFTPServer]:
    yield from _server("350")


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
    for srv in _server("202"):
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
    """Server context with a throwaway self-signed certificate."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    folder = tmp_path_factory.mktemp("ftps")
    cert_path, key_path = folder / "cert.pem", folder / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert_path, key_path)
    return ctx


@pytest.fixture
def ftps_server(server_tls: ssl.SSLContext) -> Iterator[MiniFTPServer]:
    yield from _server("502", server_tls)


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
