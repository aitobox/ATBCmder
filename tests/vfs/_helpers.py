"""Shared network VFS fakes: in-memory drivers and loopback FTP/FTPS and SSH servers."""

from __future__ import annotations

import datetime
import io
import ipaddress
import os
import select
import socket
import socketserver
import ssl
import threading
from collections.abc import Iterator
from pathlib import Path

import paramiko

from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL


class MockVFS(BaseNetworkVFS):
    def __init__(self, scheme="test"):
        super().__init__(VFSURL(scheme=scheme, user="", password="", host="localhost", port=0, path="/"))
        self._fs = {}  # dict path -> RemoteEntry
        self._connected = True

    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        entries = []
        path_prefix = path.rstrip('/') + '/'
        for k, v in self._fs.items():
            if k.startswith(path_prefix) and k != path:
                rel = k[len(path_prefix):]
                if '/' not in rel:
                    entries.append(v)
        return entries

    def stat(self, path: str) -> RemoteEntry | None:
        return self._fs.get(path)

    def download(self, remote_path: str, local_path: str) -> bool:
        if remote_path not in self._fs:
            return False
        if not self._fs[remote_path].is_dir:
            with open(local_path, 'wb') as f:
                f.write(b"mock data")
            return True
        return False

    def upload(self, local_path: str, remote_path: str) -> bool:
        if not os.path.exists(local_path):
            return False
        if os.path.isdir(local_path):
            return False
        self._fs[remote_path] = RemoteEntry(
            name=os.path.basename(remote_path),
            path=remote_path,
            is_dir=False,
            size=os.path.getsize(local_path)
        )
        return True

    def rmdir(self, path: str) -> bool:
        if path in self._fs and self._fs[path].is_dir:
            del self._fs[path]
            return True
        return False

    def remove(self, path: str) -> bool:
        if path in self._fs and not self._fs[path].is_dir:
            del self._fs[path]
            return True
        return False

    def mkdir(self, path: str) -> bool:
        self._fs[path] = RemoteEntry(
            name=os.path.basename(path),
            path=path,
            is_dir=True
        )
        return True

    def rename(self, old_path: str, new_path: str) -> bool:
        if old_path in self._fs:
            entry = self._fs.pop(old_path)
            entry.path = new_path
            entry.name = os.path.basename(new_path)
            self._fs[new_path] = entry
            return True
        return False


class ContentVFS(MockVFS):
    """MockVFS that stores file bytes and can be told to fail uploads."""

    def __init__(self) -> None:
        super().__init__("mock")
        self.data: dict[str, bytes] = {}
        self.fail_uploads = False
        self.rename_refuses_existing = True  # like SFTP

    def put(self, path: str, content: bytes) -> None:
        self._fs[path] = RemoteEntry(name=os.path.basename(path), path=path, is_dir=False, size=len(content))
        self.data[path] = content

    def upload(self, local_path: str, remote_path: str) -> bool:
        if self.fail_uploads:
            # A failed transfer leaves a truncated object behind.
            self.put(remote_path, b"")
            return False
        with open(local_path, "rb") as fh:
            self.put(remote_path, fh.read())
        return True

    def download(self, remote_path: str, local_path: str) -> bool:
        if remote_path not in self.data:
            return False
        with open(local_path, "wb") as fh:
            fh.write(self.data[remote_path])
        return True

    def remove(self, path: str) -> bool:
        self.data.pop(path, None)
        return super().remove(path)

    def rename(self, old_path: str, new_path: str) -> bool:
        if self.rename_refuses_existing and new_path in self._fs:
            return False
        if old_path in self.data:
            self.data[new_path] = self.data.pop(old_path)
        return super().rename(old_path, new_path)


class _FTPHandler(socketserver.StreamRequestHandler):
    """One control connection: just enough RFC 959 (and RFC 4217 AUTH TLS) for ftplib and fsspec."""

    def setup(self) -> None:
        # ftplib.abort() sends ABOR as urgent data; keep that byte in the normal stream.
        self.request.setsockopt(socket.SOL_SOCKET, socket.SO_OOBINLINE, 1)
        super().setup()
        self.prot_p = False

    def _reply(self, text: str) -> None:
        self.request.sendall(f"{text}\r\n".encode("latin-1"))

    def _accept(self, pasv: socket.socket | tuple[str, int] | None) -> socket.socket:
        assert pasv is not None, "transfer without PASV or PORT"
        if isinstance(pasv, tuple):
            return socket.create_connection(pasv, 5)  # active mode: the client listens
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
        pasv: socket.socket | tuple[str, int] | None = None  # a tuple is the client's PORT address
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
                try:
                    self.request = srv.tls.wrap_socket(self.request, server_side=True)
                except OSError:
                    return  # the client rejected the certificate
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
            elif cmd == "PORT":
                *ip, high, low = arg.split(",")
                pasv = (".".join(ip), int(high) << 8 | int(low))
                self._reply("200 PORT command successful")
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
        self.sessions: list[_FTPHandler] = []
        self.protected: list[str] = []  # transfer verbs whose data channel was TLS
        self.drop_next_reply: str | None = None
        self.drop_mid_transfer = False
        self.hang_up_on_abort = False
        self.reject_logins = False
        self.max_sessions = 0  # refuse logins beyond this many connections; 0 = no limit
        self.retr_gate: threading.Event | None = None  # set by hold_retr()
        self.retr_started = threading.Event()
        self.interleaved: list[str] = []  # transfers during which another command arrived
        self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _FTPHandler)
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


def ftp_server(rest_reply: str, tls: ssl.SSLContext | None = None) -> Iterator[MiniFTPServer]:
    srv = MiniFTPServer(rest_reply, tls)
    try:
        yield srv
    finally:
        srv.close()


def self_signed_tls(folder: Path) -> ssl.SSLContext:
    """Server context with a throwaway self-signed certificate for 127.0.0.1.

    The certificate is written to ``folder/cert.pem``, for a test that wants to trust it.
    """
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
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = folder / "cert.pem", folder / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert_path, key_path)
    return ctx


class _SSHStubServer(paramiko.ServerInterface):
    def __init__(self) -> None:
        self.auth_attempts: list[str] = []

    def get_allowed_auths(self, username: str) -> str:
        return "password"

    def check_auth_password(self, username: str, password: str) -> int:
        self.auth_attempts.append(password)
        return paramiko.AUTH_SUCCESSFUL

    def check_channel_request(self, kind: str, chanid: int) -> int:
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED


class _SSHStubFiles(paramiko.SFTPServerInterface):
    """Serves the same five bytes for every path."""

    def open(self, path: str, flags: int, attr: paramiko.SFTPAttributes) -> paramiko.SFTPHandle:
        handle = paramiko.SFTPHandle(flags)
        handle.readfile = io.BytesIO(b"hello")  # type: ignore[attr-defined]
        return handle


class SSHStub:
    """Minimal in-process SSH/SFTP server presenting a fixed host key."""

    def __init__(self) -> None:
        self.host_key = paramiko.RSAKey.generate(1024)
        self.server = _SSHStubServer()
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
            t.set_subsystem_handler("sftp", paramiko.SFTPServer, _SSHStubFiles)
            self._transports.append(t)
            try:
                t.start_server(server=self.server)
            except (paramiko.SSHException, OSError, EOFError):
                continue  # the client rejected the host key and hung up

    @property
    def known_hosts_name(self) -> str:
        return f"[127.0.0.1]:{self.port}"

    @property
    def open_connections(self) -> int:
        return sum(t.is_active() for t in self._transports)

    def drop_connections(self) -> None:
        for t in self._transports:
            t.close()

    def close(self) -> None:
        self._stop = True
        self._sock.close()
        self.drop_connections()
