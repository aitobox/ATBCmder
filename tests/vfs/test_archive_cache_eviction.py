"""LRU eviction of archive filesystems cached by VFSManager (#394)."""

from __future__ import annotations

import gc
import zipfile
from unittest.mock import MagicMock

import pytest

from atbcmder.vfs import vfs_manager as vm


def _make_zips(tmp_path, count):
    paths = []
    for i in range(count):
        p = tmp_path / f"a{i}.zip"
        with zipfile.ZipFile(p, "w") as zf:
            zf.writestr("hello.txt", f"payload {i}")
        paths.append(p)
    return paths


@pytest.fixture
def mgr(monkeypatch):
    manager = vm.VFSManager()
    monkeypatch.setattr(vm, "MAX_CACHED_ARCHIVES", 3)
    yield manager
    manager.clear_cache()


def _url(path):
    return f"zip://{path}!/hello.txt"


def test_lru_cap_closes_idle_archives(mgr, tmp_path):
    zips = _make_zips(tmp_path, 5)
    first_zip = None
    for i, p in enumerate(zips):
        fs, _ = mgr.get_fs(_url(p))
        if i == 0:
            first_zip = fs.zip
        del fs
    keys = [k for k in mgr._fs_cache if k.startswith("zip://")]
    assert keys == [f"zip://{p}" for p in zips[2:]]
    # The evicted, unreferenced archive was closed immediately.
    assert first_zip.fp is None


def test_recent_use_protects_archive(mgr, tmp_path):
    zips = _make_zips(tmp_path, 4)
    for p in zips[:3]:
        mgr.get_fs(_url(p))
    mgr.get_fs(_url(zips[0]))  # touch a0 -> a1 becomes least recent
    mgr.get_fs(_url(zips[3]))
    keys = list(mgr._fs_cache)
    assert f"zip://{zips[1]}" not in keys
    assert f"zip://{zips[0]}" in keys


def test_in_flight_holder_can_still_read_after_eviction(mgr, tmp_path):
    zips = _make_zips(tmp_path, 4)
    held, path = mgr.get_fs(_url(zips[0]))
    for p in zips[1:]:
        mgr.get_fs(_url(p))
    assert f"zip://{zips[0]}" not in mgr._fs_cache
    assert held.cat_file("hello.txt") == b"payload 0"

    zip_handle = held.zip
    del held
    gc.collect()
    assert zip_handle.fp is None  # released once the last holder let go


def test_evicted_archive_reopens_transparently(mgr, tmp_path):
    zips = _make_zips(tmp_path, 4)
    first, _ = mgr.get_fs(_url(zips[0]))
    del first
    for p in zips[1:]:
        mgr.get_fs(_url(p))
    again, _ = mgr.get_fs(_url(zips[0]))
    assert again.cat_file("hello.txt") == b"payload 0"


def test_network_entries_are_never_evicted(mgr, tmp_path):
    sftp = MagicMock()
    mgr._fs_cache["sftp://user@host:22"] = sftp
    mgr._fs_cache.move_to_end("sftp://user@host:22", last=False)
    for p in _make_zips(tmp_path, 5):
        mgr.get_fs(_url(p))
    assert mgr._fs_cache["sftp://user@host:22"] is sftp
    sftp.close.assert_not_called()


def test_evicted_rar_removes_temp_copy(mgr, tmp_path):
    rar = vm.RarFileSystem.__new__(vm.RarFileSystem)
    closer = MagicMock()
    rar.close = closer
    mgr._fs_cache["rar:///x.rar"] = rar
    mgr._fs_cache.move_to_end("rar:///x.rar", last=False)
    del rar
    for p in _make_zips(tmp_path, 3):
        mgr.get_fs(_url(p))
    assert "rar:///x.rar" not in mgr._fs_cache
    closer.assert_called_once()  # close() removes the RAR temp copy
