"""Archives stored on an FTP or FTPS server are opened with that connection's settings.

Regression: ``vfs://zip://::ftps://…`` went through fsspec's own FTPS client, which never
checks the certificate, so the password was sent to any server that answered. For both
protocols the same path also lost the saved "Passive mode" and "Encoding" options.
"""

from __future__ import annotations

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
from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem
from atbcmder.vfs.session_cache import VFSSessionCache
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
    VFSSessionCache.close_all()


@pytest.fixture
def plain_server() -> Iterator[MiniFTPServer]:
    VFSManager.reset_instance()
    yield from ftp_server("350")
    VFSManager.reset_instance()


@pytest.fixture
def connections(monkeypatch: pytest.MonkeyPatch) -> list[ATBFTPFileSystem]:
    """Every FTP or FTPS connection opened during the test."""
    opened: list[ATBFTPFileSystem] = []
    original = ATBFTPFileSystem.__init__

    def record(self: ATBFTPFileSystem, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        opened.append(self)

    monkeypatch.setattr(ATBFTPFileSystem, "__init__", record)
    return opened


def _scheme(server: MiniFTPServer) -> str:
    return "ftps" if server.tls else "ftp"


def _save_connection(server: MiniFTPServer, **options: Any) -> None:
    assert ConnectionManager().add_connection(ConnectionConfig(
        label="saved", scheme=_scheme(server), host="127.0.0.1", port=server.port, user="u",
        password="p", save_password=True, **options,
    ))


def _open(server: MiniFTPServer, ext: str, name: str = "a", password: str = "") -> Any:
    """Store an archive on the server and open it from the address the panel uses."""
    login = f"u:{password}" if password else "u"
    # The server sees file names as the raw bytes the client sent.
    path, encoding = f"/{name}.{ext}", "utf-8" if name.isascii() else "gbk"
    server.files[path.encode(encoding).decode("latin-1")] = ARCHIVES[ext][0]()
    uri = archive_vfs_uri(f"vfs://{_scheme(server)}://{login}@127.0.0.1:{server.port}{path}")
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
@pytest.mark.parametrize("end_session", ["tick again", "open saved connection", "disconnect"])
def test_box_unticked_in_quick_connect_counts_for_that_session_only(
    server: MiniFTPServer, ext: str, end_session: str,
) -> None:
    _save_connection(server, verify_ssl=True)
    uri = f"vfs://ftps://u@127.0.0.1:{server.port}/"
    options: dict[str, Any] = {"timeout": 15, "passive_mode": True, "encoding": "utf-8"}
    VFSSessionCache.register_temp_options(uri, verify_ssl=False, **options)
    _assert_readable(_open(server, ext), ext)

    if end_session == "tick again":
        VFSSessionCache.register_temp_options(uri, verify_ssl=True, **options)
    elif end_session == "open saved connection":
        VFSSessionCache.forget_temp_options(uri)
    else:
        VFSManager.get_instance().remove_from_cache(uri)
        VFSSessionCache.disconnect(uri)
    server.commands.clear()
    with pytest.raises(ssl.SSLCertVerificationError):
        _open(server, ext)
    assert [c for c in server.commands if c != "QUIT"] == ["AUTH TLS"]


@every_archive
@pytest.mark.parametrize("server_fixture", ["plain_server", "server"], ids=["ftp", "ftps"])
def test_other_options_reach_the_connection(
    request: pytest.FixtureRequest, connections: list[ATBFTPFileSystem], server_fixture: str, ext: str,
) -> None:
    server: MiniFTPServer = request.getfixturevalue(server_fixture)
    _save_connection(server, verify_ssl=False, passive_mode=False, encoding="gbk", timeout=7)
    _assert_readable(_open(server, ext, name="资料"), ext)  # found only if its name is sent as GBK
    assert server.sent("PORT") and not server.sent("PASV")
    assert [fs.ftp.timeout for fs in connections] == [7]


@every_archive
def test_ftp_defaults_without_a_saved_connection(
    plain_server: MiniFTPServer, connections: list[ATBFTPFileSystem], ext: str,
) -> None:
    _assert_readable(_open(plain_server, ext, password="p"), ext)
    assert [fs.ftp.encoding for fs in connections] == ["latin-1"]
    assert plain_server.sent("PASV") and not plain_server.sent("PORT")


@every_archive
def test_ftp_options_survive_a_reconnect(
    plain_server: MiniFTPServer, connections: list[ATBFTPFileSystem], ext: str,
) -> None:
    _save_connection(plain_server, passive_mode=False, encoding="gbk")
    _open(plain_server, ext, name="资料")
    plain_server.commands.clear()
    plain_server.drop_idle()
    (fs,) = connections
    fs.invalidate_cache()
    assert [entry["name"] for entry in fs.ls("/")] == [f"/资料.{ext}"]
    assert plain_server.sent("USER")
    assert plain_server.sent("PORT") and not plain_server.sent("PASV")


@every_archive
def test_reconnect_checks_the_certificate_again(
    server: MiniFTPServer, tls_folder: Path, monkeypatch: pytest.MonkeyPatch,
    connections: list[ATBFTPFileSystem], ext: str,
) -> None:
    """A dropped connection logs in again by itself, so that login must be checked as well."""
    with monkeypatch.context() as trusted:
        trusted.setenv("SSL_CERT_FILE", str(tls_folder / "cert.pem"))
        _open(server, ext, password="p")
    server.commands.clear()
    server.drop_idle()
    (fs,) = connections
    fs.invalidate_cache()  # a cached listing needs no connection
    with pytest.raises(ssl.SSLCertVerificationError):
        fs.ls("/")
    assert server.commands == ["AUTH TLS"]


@every_archive
def test_archive_in_a_folder_with_a_double_colon_opens(plain_server: MiniFTPServer, ext: str) -> None:
    _assert_readable(_open(plain_server, ext, name="a::b/pack", password="p"), ext)


@every_archive
def test_double_colon_in_the_folder_name_keeps_the_certificate_check(server: MiniFTPServer, ext: str) -> None:
    with pytest.raises(ssl.SSLCertVerificationError):
        _open(server, ext, name="a::b/pack", password="p")
    assert server.commands == ["AUTH TLS"]
