"""Archives stored on an FTPS server are opened with that connection's settings.

Regression: ``vfs://zip://::ftps://…`` went through fsspec's own FTPS client, which never
checks the certificate, so the password was sent to any server that answered. The same path
also lost the saved "Passive mode" and "Encoding" options.
"""

from __future__ import annotations

import ftplib
import io
import ssl
import tarfile
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from atbcmder.core.fs_loaders import archive_vfs_uri
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.vfs_manager import VFSManager
from tests._paths import RAR_FIXTURES_DIR
from tests.vfs._helpers import MiniFTPServer, ftp_server, self_signed_tls


def _zip() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("hello.txt", b"hello")
    return out.getvalue()


def _tar_gz() -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        member = tarfile.TarInfo("hello.txt")
        member.size = 5
        archive.addfile(member, io.BytesIO(b"hello"))
    return out.getvalue()


def _7z() -> bytes:
    py7zr = pytest.importorskip("py7zr")
    out = io.BytesIO()
    with py7zr.SevenZipFile(out, "w") as archive:
        archive.writestr(b"hello", "hello.txt")
    return out.getvalue()


def _rar() -> bytes:
    pytest.importorskip("rarfile")
    return (RAR_FIXTURES_DIR / "rar5-subdirs.rar").read_bytes()


# extension -> (archive builder, a member, its size)
ARCHIVES: dict[str, tuple[Callable[[], bytes], str, int]] = {
    "zip": (_zip, "hello.txt", 5),
    "tar.gz": (_tar_gz, "hello.txt", 5),
    "7z": (_7z, "hello.txt", 5),
    "rar": (_rar, "sub/dir1/file1.txt", 6),
}
every_archive = pytest.mark.parametrize("ext", list(ARCHIVES))


@pytest.fixture(scope="module")
def tls_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("ftps")


@pytest.fixture(scope="module")
def server_tls(tls_folder: Path) -> ssl.SSLContext:
    return self_signed_tls(tls_folder)


@pytest.fixture
def server(server_tls: ssl.SSLContext) -> Iterator[MiniFTPServer]:
    VFSManager.reset_instance()
    yield from ftp_server("350", server_tls)
    VFSManager.reset_instance()


def _save_connection(server: MiniFTPServer, **options: Any) -> None:
    assert ConnectionManager().add_connection(ConnectionConfig(
        label="ftps", scheme="ftps", host="127.0.0.1", port=server.port, user="u",
        password="p", save_password=True, **options,
    ))


def _open(server: MiniFTPServer, ext: str, name: str = "a", password: str = "") -> Any:
    """Store an archive on the server and open it from the address the panel uses."""
    login = f"u:{password}" if password else "u"
    # The server sees file names as the raw bytes the client sent.
    path, encoding = f"/{name}.{ext}", "utf-8" if name.isascii() else "gbk"
    server.files[path.encode(encoding).decode("latin-1")] = ARCHIVES[ext][0]()
    uri = archive_vfs_uri(f"vfs://ftps://{login}@127.0.0.1:{server.port}{path}")
    assert uri
    return VFSManager.get_instance().get_fs(uri)[0]


def _assert_readable(fs: Any, ext: str) -> None:
    _, member, size = ARCHIVES[ext]
    with fs.open(member, "rb") as f:
        assert len(f.read()) == size


@every_archive
def test_untrusted_certificate_stops_before_the_login(server: MiniFTPServer, ext: str) -> None:
    with pytest.raises(ssl.SSLCertVerificationError):
        _open(server, ext, password="p")
    assert server.commands == ["AUTH TLS"]


@every_archive
def test_ticked_box_of_a_saved_connection_stops_before_the_login(server: MiniFTPServer, ext: str) -> None:
    _save_connection(server, verify_ssl=True)
    with pytest.raises(ssl.SSLCertVerificationError):
        _open(server, ext)
    assert server.commands == ["AUTH TLS"]


@every_archive
def test_trusted_certificate_opens(
    server: MiniFTPServer, tls_folder: Path, monkeypatch: pytest.MonkeyPatch, ext: str,
) -> None:
    monkeypatch.setenv("SSL_CERT_FILE", str(tls_folder / "cert.pem"))
    _assert_readable(_open(server, ext, password="p"), ext)
    assert "RETR" in server.protected  # the data channel is encrypted too


@every_archive
def test_unticked_box_opens(server: MiniFTPServer, ext: str) -> None:
    _save_connection(server, verify_ssl=False)
    _assert_readable(_open(server, ext), ext)
    assert "PASS p" in server.commands
    assert "RETR" in server.protected


@every_archive
def test_other_options_reach_the_connection(
    server: MiniFTPServer, monkeypatch: pytest.MonkeyPatch, ext: str,
) -> None:
    clients: list[ftplib.FTP_TLS] = []

    class RecordedFTPS(ftplib.FTP_TLS):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            clients.append(self)

    monkeypatch.setattr("ftplib.FTP_TLS", RecordedFTPS)
    _save_connection(server, verify_ssl=False, passive_mode=False, encoding="gbk", timeout=7)
    _assert_readable(_open(server, ext, name="资料"), ext)  # found only if its name is sent as GBK
    assert server.sent("PORT") and not server.sent("PASV")
    assert [client.timeout for client in clients] == [7]


@every_archive
def test_reconnect_checks_the_certificate_again(
    server: MiniFTPServer, tls_folder: Path, monkeypatch: pytest.MonkeyPatch, ext: str,
) -> None:
    """A dropped connection logs in again by itself, so that login must be checked as well."""
    with monkeypatch.context() as trusted:
        trusted.setenv("SSL_CERT_FILE", str(tls_folder / "cert.pem"))
        remote = _backing_connection(monkeypatch, lambda: _open(server, ext, password="p"))
    server.commands.clear()
    server.drop_idle()
    with pytest.raises(ssl.SSLCertVerificationError):
        remote.ls("/")
    assert server.commands == ["AUTH TLS"]


def _backing_connection(monkeypatch: pytest.MonkeyPatch, open_archive: Callable[[], Any]) -> Any:
    """The FTP filesystem that ``open_archive`` connects with."""
    from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem

    connected: list[Any] = []
    original = ATBFTPFileSystem.__init__

    def record(self: Any, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        connected.append(self)

    monkeypatch.setattr(ATBFTPFileSystem, "__init__", record)
    open_archive()
    assert len(connected) == 1
    return connected[0]
