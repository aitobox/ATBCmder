"""Regression tests for #227: network transfers never follow links into deletes."""
from __future__ import annotations

import os
import stat
from pathlib import Path
from unittest.mock import MagicMock, patch

import paramiko
import pytest

from atbcmder.core import elevated_helper as h
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.vfs.base_network import VFSURL, BaseNetworkVFS, RemoteEntry
from atbcmder.vfs.dropbox_vfs import DropboxVFS
from atbcmder.vfs.gdrive_vfs import GDriveVFS
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.sftp_vfs import SFTPVFS
from atbcmder.vfs.webdav_vfs import WebDAVVFS


class TreeVFS(BaseNetworkVFS):
    """In-memory VFS with real folder semantics and SFTP-like symbolic links.

    ``listdir`` on a link lists the link target and ``rename`` moves whole
    subtrees, so code that follows links or deletes early is caught.
    """

    def __init__(self, scheme: str = "sftp") -> None:
        super().__init__(VFSURL(scheme=scheme, user="", password="", host="h", port=0, path="/"))
        self._connected = True
        self.dirs: set[str] = {"/"}
        self.files: dict[str, bytes] = {}
        self.links: dict[str, str] = {}
        self.fail_listdir: set[str] = set()
        self.fail_rename_from: set[str] = set()
        self.rmdir_calls: list[str] = []

    # helpers
    def add_dir(self, path: str) -> None:
        self.dirs.add(path)

    def add_file(self, path: str, data: bytes = b"x") -> None:
        self.files[path] = data

    def add_link(self, path: str, target: str) -> None:
        self.links[path] = target

    def _resolve(self, path: str) -> str:
        return self.links.get(path, path)

    def _all(self) -> list[str]:
        return list(self.dirs) + list(self.files) + list(self.links)

    def _children(self, path: str) -> list[str]:
        prefix = path.rstrip("/") + "/"
        return [p for p in self._all() if p.startswith(prefix) and "/" not in p[len(prefix):] and p != path]

    # BaseNetworkVFS
    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def _entry(self, path: str) -> RemoteEntry | None:
        name = path.rstrip("/").rsplit("/", 1)[-1]
        if path in self.links:
            target = self.links[path]
            return RemoteEntry(name=name, path=path, is_dir=target in self.dirs, is_link=True,
                               size=len(self.files.get(target, b"")))
        if path in self.dirs:
            return RemoteEntry(name=name, path=path, is_dir=True)
        if path in self.files:
            return RemoteEntry(name=name, path=path, is_dir=False, size=len(self.files[path]))
        return None

    def stat(self, path: str) -> RemoteEntry | None:
        return self._entry(path)

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        if path in self.fail_listdir:
            self.last_error = "permission denied"
            return []
        real = self._resolve(path)
        out = []
        for child in self._children(real):
            entry = self._entry(child)
            if child in self.links:
                entry.is_dir = False  # readdir reports the link itself (lstat)
            out.append(entry)
        return out

    def download(self, remote_path: str, local_path: str) -> bool:
        real = self._resolve(remote_path)
        if real not in self.files:
            return False
        Path(local_path).write_bytes(self.files[real])
        return True

    def upload(self, local_path: str, remote_path: str) -> bool:
        self.files[remote_path] = Path(local_path).read_bytes()
        return True

    def rmdir(self, path: str) -> bool:
        self.rmdir_calls.append(path)
        if path not in self.dirs or self._children(path):
            return False
        self.dirs.discard(path)
        return True

    def remove(self, path: str) -> bool:
        if path in self.links:
            del self.links[path]
            return True
        if path in self.files:
            del self.files[path]
            return True
        return False

    def mkdir(self, path: str) -> bool:
        self.dirs.add(path)
        return True

    def rename(self, old_path: str, new_path: str) -> bool:
        if old_path in self.fail_rename_from or self._entry(new_path) is not None:
            return False
        if self._entry(old_path) is None:
            return False

        def move(p: str) -> str:
            return new_path + p[len(old_path):] if p == old_path or p.startswith(old_path + "/") else p

        self.dirs = {move(p) for p in self.dirs}
        self.files = {move(p): v for p, v in self.files.items()}
        self.links = {move(p): v for p, v in self.links.items()}
        return True


def _worker(sources: list[str], dest: str, *, move: bool, mode: str = ConflictMode.OVERWRITE) -> NetworkTransferWorker:
    return NetworkTransferWorker(sources, dest, move=move, options=CopyOptions(conflict_file=mode))


def _run(worker: NetworkTransferWorker, vfs: TreeVFS) -> tuple[bool, str]:
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs):
        worker.run()
    return results[-1]


# --- local -> VFS ------------------------------------------------------------------------

def test_local_move_never_follows_link_to_outside_folder(tmp_path: Path) -> None:
    outside = tmp_path / "Documents"
    outside.mkdir()
    (outside / "precious.txt").write_text("keep")
    src = tmp_path / "folder"
    src.mkdir()
    (src / "a.txt").write_text("a")
    (src / "L").symlink_to(outside)
    vfs = TreeVFS()
    vfs.add_dir("/remote")

    ok, msg = _run(_worker([str(src)], "vfs://sftp://h/remote", move=True), vfs)

    assert not ok and "L" in msg
    assert (outside / "precious.txt").read_text() == "keep"
    assert (src / "L").is_symlink() and src.is_dir()  # source kept: the link was skipped
    assert "/remote/folder/a.txt" in vfs.files
    assert not any("precious" in p for p in vfs.files)


def test_local_move_uploads_file_link_content_and_unlinks_only_the_link(tmp_path: Path) -> None:
    target = tmp_path / "real.txt"
    target.write_text("content")
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    vfs = TreeVFS()
    vfs.add_dir("/remote")

    ok, _ = _run(_worker([str(link)], "vfs://sftp://h/remote", move=True), vfs)

    assert ok
    assert vfs.files["/remote/link.txt"] == b"content"
    assert not os.path.lexists(link)
    assert target.read_text() == "content"


def test_local_file_onto_remote_folder_is_type_mismatch(tmp_path: Path) -> None:
    src = tmp_path / "item"
    src.write_text("file")
    vfs = TreeVFS()
    vfs.add_dir("/remote")
    vfs.add_dir("/remote/item")
    vfs.add_file("/remote/item/inner.txt", b"inner")

    ok, msg = _run(_worker([str(src)], "vfs://sftp://h/remote", move=False), vfs)

    assert not ok and "non-directory" in msg
    assert vfs.files["/remote/item/inner.txt"] == b"inner"


def test_local_file_overwrites_remote_link_not_its_target(tmp_path: Path) -> None:
    src = tmp_path / "item"
    src.write_text("new")
    vfs = TreeVFS()
    vfs.add_dir("/remote")
    vfs.add_dir("/data")
    vfs.add_file("/data/keep.txt", b"keep")
    vfs.add_link("/remote/item", "/data")

    ok, _ = _run(_worker([str(src)], "vfs://sftp://h/remote", move=False), vfs)

    assert ok
    assert vfs.files["/remote/item"] == b"new"
    assert vfs.files["/data/keep.txt"] == b"keep"


# --- VFS -> local ------------------------------------------------------------------------

def _remote_tree_with_link() -> TreeVFS:
    vfs = TreeVFS()
    vfs.add_dir("/other")
    vfs.add_file("/other/precious.txt", b"keep")
    vfs.add_dir("/remote")
    vfs.add_dir("/remote/dir")
    vfs.add_file("/remote/dir/a.txt", b"a")
    vfs.add_link("/remote/dir/L", "/other")
    return vfs


def test_remote_move_to_local_skips_link_to_folder(tmp_path: Path) -> None:
    vfs = _remote_tree_with_link()

    ok, msg = _run(_worker(["vfs://sftp://h/remote/dir"], str(tmp_path), move=True), vfs)

    assert not ok and "/remote/dir/L" in msg
    assert vfs.files["/other/precious.txt"] == b"keep"
    assert "/remote/dir/L" in vfs.links and "/remote/dir" in vfs.dirs
    assert (tmp_path / "dir" / "a.txt").read_bytes() == b"a"
    assert not (tmp_path / "dir" / "L").exists()


def test_remote_move_to_other_vfs_skips_link_to_folder(tmp_path: Path) -> None:
    src = _remote_tree_with_link()
    dst = TreeVFS()
    dst.add_dir("/dest")
    worker = _worker([], "/dest", move=True)
    worker._errors = []
    complete = worker._copy_or_move_vfs_to_vfs_recursive(src, "/remote/dir", dst, "/dest/dir", True)

    assert complete is False
    assert src.files["/other/precious.txt"] == b"keep"
    assert "/remote/dir" in src.dirs
    assert dst.files == {"/dest/dir/a.txt": b"a"}


def test_remote_scan_does_not_descend_into_links() -> None:
    vfs = _remote_tree_with_link()
    vfs.add_link("/other/loop", "/other")  # a link loop must not recurse
    worker = _worker([], "/x", move=False)
    worker._errors = []
    files, _ = worker._scan_vfs_recursive(vfs, "/remote/dir")
    assert files == 2


def test_move_keeps_source_folder_when_a_child_was_skipped(tmp_path: Path) -> None:
    vfs = TreeVFS()
    vfs.add_dir("/remote")
    vfs.add_dir("/remote/dir")
    vfs.add_file("/remote/dir/a.txt", b"a")
    vfs.add_file("/remote/dir/b.txt", b"b")
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / "b.txt").write_text("existing")

    ok, _ = _run(_worker(["vfs://sftp://h/remote/dir"], str(tmp_path), move=True, mode=ConflictMode.SKIP), vfs)

    assert ok
    assert "/remote/dir/a.txt" not in vfs.files
    assert vfs.files["/remote/dir/b.txt"] == b"b"
    assert "/remote/dir" in vfs.dirs and "/remote/dir" not in vfs.rmdir_calls


def test_move_keeps_source_folder_when_listing_fails(tmp_path: Path) -> None:
    vfs = TreeVFS()
    vfs.add_dir("/remote")
    vfs.add_dir("/remote/dir")
    vfs.add_file("/remote/dir/a.txt", b"a")
    vfs.fail_listdir.add("/remote/dir")

    ok, msg = _run(_worker(["vfs://sftp://h/remote/dir"], str(tmp_path), move=True), vfs)

    assert not ok and "permission denied" in msg
    assert vfs.rmdir_calls == []
    assert vfs.files["/remote/dir/a.txt"] == b"a"


def test_remote_file_onto_local_folder_is_type_mismatch(tmp_path: Path) -> None:
    vfs = TreeVFS()
    vfs.add_dir("/remote")
    vfs.add_file("/remote/item", b"file")
    (tmp_path / "item").mkdir()
    (tmp_path / "item" / "inner.txt").write_text("inner")

    ok, msg = _run(_worker(["vfs://sftp://h/remote/item"], str(tmp_path), move=True), vfs)

    assert not ok and "non-directory" in msg
    assert (tmp_path / "item" / "inner.txt").read_text() == "inner"
    assert vfs.files["/remote/item"] == b"file"


# --- same-backend move ---------------------------------------------------------------------

def _same_backend() -> TreeVFS:
    vfs = TreeVFS()
    vfs.add_dir("/a")
    vfs.add_dir("/b")
    vfs.add_file("/a/f.txt", b"new")
    vfs.add_file("/b/f.txt", b"old")
    return vfs


def test_same_backend_move_keeps_target_when_rename_fails() -> None:
    vfs = _same_backend()
    vfs.fail_rename_from.add("/a/f.txt")

    ok, _ = _run(_worker(["vfs://sftp://h/a/f.txt"], "vfs://sftp://h/b", move=True), vfs)

    assert not ok
    assert vfs.files["/b/f.txt"] == b"old"
    assert vfs.files["/a/f.txt"] == b"new"
    assert not any(p.endswith(".atbold") for p in vfs.files)


def test_same_backend_move_overwrite_replaces_target() -> None:
    vfs = _same_backend()

    ok, _ = _run(_worker(["vfs://sftp://h/a/f.txt"], "vfs://sftp://h/b", move=True), vfs)

    assert ok
    assert vfs.files == {"/b/f.txt": b"new"}


def test_same_backend_move_file_onto_folder_is_type_mismatch() -> None:
    vfs = TreeVFS()
    vfs.add_dir("/a")
    vfs.add_dir("/b")
    vfs.add_file("/a/x", b"file")
    vfs.add_dir("/b/x")
    vfs.add_file("/b/x/inner.txt", b"inner")

    ok, msg = _run(_worker(["vfs://sftp://h/a/x"], "vfs://sftp://h/b", move=True), vfs)

    assert not ok and "non-directory" in msg
    assert vfs.files["/b/x/inner.txt"] == b"inner"
    assert vfs.files["/a/x"] == b"file"


# --- link-safe removal -----------------------------------------------------------------------

def test_remove_recursive_removes_link_not_target() -> None:
    vfs = _remote_tree_with_link()
    worker = _worker([], "/x", move=False)
    worker._errors = []
    assert worker._remove_vfs_recursive(vfs, "/remote/dir") is True
    assert vfs.files == {"/other/precious.txt": b"keep"}
    assert "/remote/dir" not in vfs.dirs


def test_base_rmtree_removes_link_not_target() -> None:
    vfs = _remote_tree_with_link()
    assert vfs.rmtree("/remote/dir/L") is True
    assert vfs.files["/other/precious.txt"] == b"keep"
    assert "/remote/dir/L" not in vfs.links


def test_base_rmtree_stops_when_listing_fails() -> None:
    vfs = _remote_tree_with_link()
    vfs.fail_listdir.add("/remote/dir")
    assert vfs.rmtree("/remote/dir") is False
    assert vfs.rmdir_calls == []


# --- backends ----------------------------------------------------------------------------------

def _backend(cls: type, entries: list[RemoteEntry], *, listing_error: str = "", is_dir: bool = True):
    inst = object.__new__(cls)
    inst.last_error = ""
    inst.stat = lambda path: RemoteEntry(name="d", path=path, is_dir=is_dir)

    def listdir(path: str = "") -> list[RemoteEntry]:
        inst.last_error = listing_error
        return [] if listing_error else entries

    inst.listdir = listdir
    inst.remove = MagicMock(return_value=True)
    if cls is WebDAVVFS:
        inst._client = MagicMock()
        inst._remote_root = ""
    return inst


def _deleted(inst) -> bool:
    if isinstance(inst, WebDAVVFS):
        return inst._client.clean.called
    return inst.remove.called


@pytest.mark.parametrize("cls", [DropboxVFS, GDriveVFS, WebDAVVFS])
def test_rmdir_refuses_non_empty_folder(cls: type) -> None:
    inst = _backend(cls, [RemoteEntry(name="child", path="/d/child", is_dir=False)])
    assert inst.rmdir("/d") is False
    assert not _deleted(inst)


@pytest.mark.parametrize("cls", [DropboxVFS, GDriveVFS, WebDAVVFS])
def test_rmdir_refuses_when_listing_failed(cls: type) -> None:
    inst = _backend(cls, [], listing_error="timeout")
    assert inst.rmdir("/d") is False
    assert not _deleted(inst)


@pytest.mark.parametrize("cls", [DropboxVFS, GDriveVFS, WebDAVVFS])
def test_rmdir_refuses_a_file(cls: type) -> None:
    inst = _backend(cls, [], is_dir=False)
    assert inst.rmdir("/d") is False
    assert not _deleted(inst)


@pytest.mark.parametrize("cls", [DropboxVFS, GDriveVFS, WebDAVVFS])
def test_rmdir_removes_empty_folder(cls: type) -> None:
    inst = _backend(cls, [])
    assert inst.rmdir("/d") is True
    assert _deleted(inst)


def _sftp_with(lstat_mode: int, stat_mode: int | None) -> SFTPVFS:
    inst = object.__new__(SFTPVFS)
    inst.last_error = ""
    sftp = MagicMock()
    link_attr = paramiko.SFTPAttributes()
    link_attr.st_mode = lstat_mode
    link_attr.st_size = 7
    sftp.lstat.return_value = link_attr
    if stat_mode is None:
        sftp.stat.side_effect = IOError("dangling")
    else:
        target = paramiko.SFTPAttributes()
        target.st_mode = stat_mode
        target.st_size = 4096
        sftp.stat.return_value = target
    inst._sftp = sftp
    return inst


def test_sftp_stat_reports_link_to_folder() -> None:
    entry = _sftp_with(stat.S_IFLNK | 0o777, stat.S_IFDIR | 0o755).stat("/home/L")
    assert entry.is_link and entry.is_dir and entry.name == "L"


def test_sftp_stat_reports_dangling_link_as_non_folder() -> None:
    entry = _sftp_with(stat.S_IFLNK | 0o777, None).stat("/home/L")
    assert entry.is_link and not entry.is_dir


def test_sftp_stat_regular_file_uses_lstat_only() -> None:
    inst = _sftp_with(stat.S_IFREG | 0o644, stat.S_IFREG | 0o644)
    entry = inst.stat("/home/f")
    assert not entry.is_link and not entry.is_dir and entry.size == 7
    inst._sftp.stat.assert_not_called()


# --- elevated helper -------------------------------------------------------------------------

@pytest.mark.parametrize("op", ["copy", "move"])
def test_elevated_file_onto_folder_is_refused(tmp_path: Path, op: str) -> None:
    src = tmp_path / "f.txt"
    src.write_text("file")
    target = tmp_path / "dir"
    target.mkdir()
    (target / "inner.txt").write_text("inner")

    assert h.main([op, "--overwrite", str(src), str(target)]) == h.EXIT_ERROR
    assert (target / "inner.txt").read_text() == "inner"
    assert src.read_text() == "file"


def test_elevated_link_onto_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "real.txt").write_text("r")
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "real.txt")
    target = tmp_path / "dir"
    target.mkdir()
    (target / "inner.txt").write_text("inner")

    assert h.main(["copy", "--overwrite", str(link), str(target)]) == h.EXIT_ERROR
    assert (target / "inner.txt").read_text() == "inner"
