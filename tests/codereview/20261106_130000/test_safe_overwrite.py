"""Issue #112: overwrites must not destroy the destination before the copy succeeds."""
import os

import pytest

from atbcmder.core import file_ops, stream_copy_worker
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker, rename_file


def _leftovers(d):
    return [n for n in os.listdir(d) if n.endswith(".atbtmp")]


def test_copy_worker_overwrite_failure_keeps_original(tmp_path, monkeypatch):
    src = tmp_path / "s" / "a.bin"
    src.parent.mkdir()
    src.write_bytes(b"N" * 4096)
    dst_dir = tmp_path / "d"
    dst_dir.mkdir()
    (dst_dir / "a.bin").write_bytes(b"ORIGINAL")

    def boom(self, *a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(CopyMoveWorker, "_emit_detailed_progress", boom)
    w = CopyMoveWorker([str(src)], str(dst_dir), options=CopyOptions(conflict_file=ConflictMode.OVERWRITE))
    w.run()
    assert (dst_dir / "a.bin").read_bytes() == b"ORIGINAL"
    assert _leftovers(dst_dir) == []


def test_copy_worker_overwrite_success_replaces(tmp_path):
    src = tmp_path / "a.bin"
    src.write_bytes(b"NEW")
    dst_dir = tmp_path / "d"
    dst_dir.mkdir()
    (dst_dir / "a.bin").write_bytes(b"OLD")
    w = CopyMoveWorker([str(src)], str(dst_dir), options=CopyOptions(conflict_file=ConflictMode.OVERWRITE))
    w.run()
    assert (dst_dir / "a.bin").read_bytes() == b"NEW"
    assert _leftovers(dst_dir) == []


def test_stream_copy_local_failure_keeps_original(tmp_path):
    from fsspec.implementations.local import LocalFileSystem

    fs = LocalFileSystem()
    src = tmp_path / "a.bin"
    src.write_bytes(b"N" * 100)
    dst = tmp_path / "out.bin"
    dst.write_bytes(b"ORIGINAL")

    def cb(n):
        raise OSError("drop")

    with pytest.raises(OSError):
        stream_copy_worker.stream_copy_file(fs, str(src), fs, str(dst), chunk_size=10, progress_callback=cb)
    assert dst.read_bytes() == b"ORIGINAL"
    assert _leftovers(tmp_path) == []


def test_stream_copy_local_success_replaces(tmp_path):
    from fsspec.implementations.local import LocalFileSystem

    fs = LocalFileSystem()
    src = tmp_path / "a.bin"
    src.write_bytes(b"NEW")
    dst = tmp_path / "out.bin"
    dst.write_bytes(b"OLD")
    stream_copy_worker.stream_copy_file(fs, str(src), fs, str(dst))
    assert dst.read_bytes() == b"NEW"
    assert _leftovers(tmp_path) == []


def test_vfs_rename_refuses_existing_target(monkeypatch):
    class FS:
        def exists(self, p):
            return True

        def mv(self, *a):
            raise AssertionError("must not rename")

    class VM:
        def get_fs(self, url):
            return FS(), "/x"

    from atbcmder.vfs import vfs_manager

    monkeypatch.setattr(vfs_manager.VFSManager, "get_instance", classmethod(lambda cls: VM()))
    res = rename_file("vfs://a/b", "vfs://a/c")
    assert res.success is False


def test_cloud_append_mode_unsupported():
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter

    adapter = CloudVFSAdapter.__new__(CloudVFSAdapter)
    with pytest.raises(OSError):
        adapter._open("/x", mode="ab")
