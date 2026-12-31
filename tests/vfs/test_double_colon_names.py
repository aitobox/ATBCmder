"""``::`` only joins an archive to its location, as in ``vfs://zip://inner::sftp://host/a.zip``.

Anywhere else it belongs to a name or to an IPv6 host. Regression: every address holding ``::``
was cut there, so going up from ``sftp://me@host/a::b`` led to the host ``host::b``, and a server
such as ``[::1]`` could not be opened at all.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.platform.terminal import resolve_terminal_cwd
from atbcmder.vfs.vfs_manager import VFSManager, join_vfs_uri, make_vfs_uri, sibling_path


@pytest.fixture(autouse=True)
def _fresh_manager() -> Iterator[None]:
    VFSManager.reset_instance()
    yield
    VFSManager.reset_instance()


def _parent(uri: str) -> tuple[str, str] | None:
    model = FileSystemModel()
    try:
        model._path = uri
        return model.parent_target()
    finally:
        model.shutdown()


# ── folders on a server ────────────────────────────────────────────────────

SERVERS = [("sftp://me@host.example", "host.example"), ("sftp://me@[::1]", "::1"), ("ftp://[fe80::1:2]:2121", "fe80::1:2")]
every_server = pytest.mark.parametrize(("server", "host"), SERVERS, ids=["name", "ipv6", "ipv6 with port"])


@every_server
@pytest.mark.parametrize("path", ["/::", "/a::b", "/x::/y", "/docs"])
def test_folder_is_read_as_a_path_on_its_server(server: str, host: str, path: str) -> None:
    parsed = VFSManager.get_instance().parse_url(f"vfs://{server}{path}")
    assert (parsed["scheme"], parsed["host"], parsed["clean_path"]) == (server.split(":")[0], host, path)


@every_server
def test_addresses_built_from_a_folder_stay_on_its_server(qapp: object, server: str, host: str) -> None:
    folder = f"vfs://{server}/top/a::b"
    assert make_vfs_uri(folder, "/top/a::b/file") == f"{folder}/file"
    assert join_vfs_uri(folder, "file") == f"{folder}/file"
    assert sibling_path(folder, "new") == f"vfs://{server}/top/new"
    assert _parent(folder) == (f"vfs://{server}/top/", "a::b")


# ── archives ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("archive", [
    "sftp://me@host.example/pack.zip", "sftp://me@host.example/a::b/pack.zip", "sftp://me@[::1]/pack.zip",
])
@pytest.mark.parametrize("folder", ["docs", "in::ner", "::"])
def test_archive_address_is_cut_between_folder_and_archive(qapp: object, archive: str, folder: str) -> None:
    inside = f"vfs://zip://top/{folder}::{archive}"
    parsed = VFSManager.get_instance().parse_url(inside)
    assert (parsed["scheme"], parsed["clean_path"], parsed["target_url"]) == ("zip", f"top/{folder}", archive)
    assert make_vfs_uri(inside, "/top/file") == f"vfs://zip://top/file::{archive}"
    assert join_vfs_uri(inside, "file") == f"vfs://zip:///top/{folder}/file::{archive}"
    assert sibling_path(inside, "new") == f"vfs://zip://top/new::{archive}"
    assert _parent(inside) == (f"vfs://zip://top::{archive}/", folder)
    assert _parent(f"vfs://zip://::{archive}/") == (f"vfs://{archive.removesuffix('pack.zip')}", "pack.zip")


def _zip() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("in::ner/hello.txt", b"hello")
    return out.getvalue()


def _read(uri: str) -> bytes:
    fs, path = VFSManager.get_instance().get_fs(uri)
    with fs.open(path, "rb") as f:
        return f.read()


def test_local_archive_in_such_a_folder_opens(qapp: object, tmp_path: Path) -> None:
    pack = tmp_path / "a::b" / "pack.zip"
    pack.parent.mkdir()
    pack.write_bytes(_zip())
    assert _read(f"vfs://{pack}/in::ner/hello.txt") == b"hello"
    assert _parent(f"vfs://{pack}/in::ner/") == (f"vfs://{pack}/", "in::ner")
    assert _parent(f"vfs://{pack}/") == (str(pack.parent), "pack.zip")


# ── terminal ───────────────────────────────────────────────────────────────

def test_terminal_does_not_take_a_remote_folder_for_a_local_one(tmp_path: Path) -> None:
    pack = tmp_path / "pack.zip"
    pack.write_bytes(_zip())
    assert resolve_terminal_cwd(f"vfs://zip://docs::{pack}")[0] == str(tmp_path)
    assert resolve_terminal_cwd(f"vfs://sftp://me@host.example/x::{pack}")[0] != str(tmp_path)
