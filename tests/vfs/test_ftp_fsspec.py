"""FTP transfers against servers without ``REST`` support.

Regression for #411: an Android FTP server listed fine, but every copy failed with
``502 Command not recognized`` because fsspec sends ``REST 0`` before the first block of
every download and upload. The tests run a small in-process FTP server whose ``REST``
reply is configurable, so the real ftplib/fsspec command stream is exercised.
"""

from __future__ import annotations

import os
import socket
import socketserver
import threading
from collections.abc import Iterator
from pathlib import Path

import fsspec
import pytest
from fsspec.implementations.local import LocalFileSystem

from atbcmder.core.stream_copy_worker import CancelledError, stream_copy_file
from atbcmder.vfs import vfs_manager  # noqa: F401  (registers ATBFTPFileSystem for ftp://)
from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem
from atbcmder.vfs.ftps_fsspec import ATBFTPSFileSystem

PAYLOAD = bytes(range(256)) * 1200  # 300 KiB: several 64 KiB fsspec blocks


class _Handler(socketserver.StreamRequestHandler):
    """One control connection: just enough RFC 959 for ftplib and fsspec."""

    def setup(self) -> None:
        # ftplib.abort() sends ABOR as urgent data; keep that byte in the normal stream.
        self.request.setsockopt(socket.SOL_SOCKET, socket.SO_OOBINLINE, 1)
        super().setup()

    def _reply(self, text: str) -> None:
        self.wfile.write(f"{text}\r\n".encode("latin-1"))

    def _accept(self, pasv: socket.socket | None) -> socket.socket:
        assert pasv is not None, "transfer without PASV"
        pasv.settimeout(5)
        conn, _ = pasv.accept()
        pasv.close()
        return conn

    def handle(self) -> None:
        srv: MiniFTPServer = self.server.ftpd  # type: ignore[attr-defined]
        self._reply("220 mini ftpd")
        rest = 0
        pasv: socket.socket | None = None
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            line = raw.decode("latin-1").strip("\r\n").lstrip("\xff\xf4\xf2")
            cmd, _, arg = line.partition(" ")
            cmd = cmd.upper()
            srv.commands.append(line)
            if cmd == "USER":
                self._reply("331 Password required")
            elif cmd == "PASS":
                self._reply("230 Logged in")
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
                try:
                    conn.sendall(data[rest:])
                    ok = True
                except OSError:
                    ok = False
                conn.close()
                rest = 0
                self._reply("226 Transfer complete" if ok else "426 Transfer aborted")
            elif cmd in ("STOR", "APPE"):
                conn = self._accept(pasv)
                pasv = None
                self._reply("150 Ready to receive")
                chunks = []
                while chunk := conn.recv(65536):
                    chunks.append(chunk)
                conn.close()
                body = b"".join(chunks)
                old = srv.files.get(arg, b"")
                if cmd == "APPE":
                    srv.files[arg] = old + body
                else:
                    srv.files[arg] = old[:rest] + body if rest else body
                rest = 0
                self._reply("226 Transfer complete")
            elif cmd == "LIST":
                conn = self._accept(pasv)
                pasv = None
                self._reply("150 Listing")
                folder = (arg or "/").rstrip("/") or "/"
                lines = [
                    f"-rw-r--r-- 1 owner group {len(body)} Jan 01 00:00 {path.rsplit('/', 1)[1]}\r\n"
                    for path, body in sorted(srv.files.items())
                    if (path.rsplit("/", 1)[0] or "/") == folder
                ]
                conn.sendall("".join(lines).encode("latin-1"))
                conn.close()
                self._reply("226 Listing complete")
            elif cmd == "DELE":
                self._reply("250 Deleted" if srv.files.pop(arg, None) is not None else "550 No such file")
            else:
                # MLSD, MLST, SIZE, ABOR, EPSV ...: unknown to minimal Android servers.
                self._reply("502 Command not recognized")


class MiniFTPServer:
    """Threaded loopback FTP server with an in-memory file store."""

    def __init__(self, rest_reply: str) -> None:
        self.rest_reply = rest_reply
        self.files: dict[str, bytes] = {}
        self.commands: list[str] = []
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


def _server(rest_reply: str) -> Iterator[MiniFTPServer]:
    srv = MiniFTPServer(rest_reply)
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
