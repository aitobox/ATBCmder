"""RAR archives as a read-only VFS: panel browsing, copy-out and the fsspec backend."""

import shutil

import fsspec
import pytest

pytest.importorskip("rarfile")

from atbcmder.core import archive_drivers as ad  # noqa: E402
from atbcmder.core.fs_loaders import archive_vfs_uri  # noqa: E402
from atbcmder.vfs.rar_fs import RarFileSystem, parse_panel_rar_path  # noqa: E402
from atbcmder.vfs.vfs_manager import VFSManager  # noqa: E402
from tests._paths import RAR_FIXTURES_DIR  # noqa: E402

RAR = RAR_FIXTURES_DIR


@pytest.fixture(autouse=True)
def _no_external_tools(monkeypatch):
    monkeypatch.setattr(ad, "_rar_tools_state", {"tool": False})
    monkeypatch.setattr(ad, "_sandboxed", lambda: False)


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "docs.rar"
    shutil.copy(RAR / "rar5-subdirs.rar", path)
    return path


@pytest.fixture
def manager():
    VFSManager.reset_instance()
    yield VFSManager.get_instance()
    VFSManager.reset_instance()


def test_rar_maps_to_archive_vfs_uri(archive):
    assert archive_vfs_uri(str(archive)) == f"vfs://{archive}/"
    assert archive_vfs_uri("vfs://sftp://host/x/a.rar") == "vfs://rar://::sftp://host/x/a.rar/"


def test_panel_path_split(archive):
    assert parse_panel_rar_path(f"{archive}/sub/dir1") == (str(archive), "sub/dir1")
    assert parse_panel_rar_path(str(archive)) == (str(archive), "")
    assert parse_panel_rar_path(str(archive.parent / "nope.rar" / "x")) is None


def test_filesystem_lists_nested_dirs_and_reads_files(archive):
    fs = RarFileSystem(fo=str(archive))
    try:
        assert {e["name"] for e in fs.ls("/")} == {"/sub"}
        names = set(fs.ls("/sub", detail=False))
        assert {"/sub/dir1", "/sub/dir2", "/sub/empty", "/sub/with space", "/sub/üȵĩöḋè"} <= names
        assert fs.info("/sub/dir1/file1.txt")["size"] == 6
        assert fs.isdir("/sub/empty")
        assert len(fs.cat("/sub/with space/long fn.txt")) == 8
        with pytest.raises(IsADirectoryError):
            fs.open("/sub/dir1")
        with pytest.raises(FileNotFoundError):
            fs.info("/missing.txt")
        with pytest.raises(NotImplementedError):
            fs.open("/sub/dir1/file1.txt", "wb")
    finally:
        fs.close()


def test_filesystem_is_registered():
    assert fsspec.get_filesystem_class("rar") is RarFileSystem


def test_unsafe_member_names_are_hidden(tmp_path):
    fs = RarFileSystem(fo=str(RAR / "rar5-evil-symlink-traversal.rar"))
    try:
        assert all(".." not in e["name"] for e in fs.find("/", withdirs=True, detail=True).values())
    finally:
        fs.close()


def test_password_protected_headers_raise(tmp_path):
    with pytest.raises(ad.ArchivePasswordRequired):
        RarFileSystem(fo=str(RAR / "rar5-hpsw.rar"))


def test_remote_archive_is_downloaded_and_cleaned_up(archive):
    mem = fsspec.filesystem("memory")
    mem.pipe("/remote/docs.rar", archive.read_bytes())
    fs = RarFileSystem(fo="/remote/docs.rar", target_protocol="memory")
    temp = fs._temp_path
    assert temp and fs.cat("/sub/dir1/file1.txt")
    fs.close()
    import os
    assert not os.path.exists(temp)
    mem.rm("/remote", recursive=True)


def test_copy_out_through_vfs_manager(archive, manager, tmp_path):
    fs, inner = manager.get_fs(f"vfs://{archive}/sub/dir1/file1.txt")
    assert isinstance(fs, RarFileSystem)
    assert inner == "sub/dir1/file1.txt"
    dest = tmp_path / "out.txt"
    fs.get_file(inner, str(dest))
    assert dest.stat().st_size == 6


def test_archive_handle_released_before_overwrite(archive, manager):
    fs, _ = manager.get_fs(f"vfs://{archive}/sub")
    manager.close_archives_backed_by(str(archive))
    again, _ = manager.get_fs(f"vfs://{archive}/sub")
    assert again is not fs


def test_panel_browses_into_rar(qtbot, archive):
    from atbcmder.core.fs_model import FileSystemModel
    model = FileSystemModel()
    model.navigate_to(f"vfs://{archive}/")
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    assert "sub" in [e.name for e in model.entries]
    model.navigate_to(f"vfs://{archive}/sub/")
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    names = [e.name for e in model.entries]
    assert {"..", "dir1", "with space", "üȵĩöḋè"} <= set(names)
