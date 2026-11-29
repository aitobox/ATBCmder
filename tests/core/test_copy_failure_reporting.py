"""Injected failures in copy/move paths must surface as errors, never as success."""
from __future__ import annotations

import errno
import os

from fsspec.implementations.memory import MemoryFileSystem

from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.vfs.vfs_manager import VFSManager


def _run(qtbot, worker: CopyMoveWorker) -> tuple[bool, str]:
    with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
        worker.start()
    worker.wait()
    return blocker.args[0], blocker.args[1]


def test_oserror_mid_copy_reports_failure(qtbot, tmp_path, monkeypatch) -> None:
    src = tmp_path / "src.bin"
    src.write_bytes(b"x" * 4096)
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    real_open = open

    class _FailingReader:
        def __init__(self, fh) -> None:
            self._fh = fh

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            self._fh.close()

        def fileno(self) -> int:
            return self._fh.fileno()

        def read(self, _n: int) -> bytes:
            raise OSError(errno.EIO, "Input/output error")

    def fake_open(path, mode="r", *args, **kwargs):
        fh = real_open(path, mode, *args, **kwargs)
        if os.fspath(path) == str(src) and "r" in mode:
            return _FailingReader(fh)
        return fh

    monkeypatch.setattr("builtins.open", fake_open)
    ok, _msg = _run(qtbot, CopyMoveWorker([str(src)], str(dest_dir), move=False))

    assert ok is False
    assert not (dest_dir / "src.bin").exists()


def test_move_reports_source_dir_that_cannot_be_removed(qtbot, tmp_path, monkeypatch) -> None:
    src_dir = tmp_path / "folder"
    src_dir.mkdir()
    (src_dir / "a.txt").write_text("a")
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    real_rmdir = os.rmdir

    def fake_rmdir(path, *args, **kwargs):
        if os.fspath(path) == str(src_dir):
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_rmdir(path, *args, **kwargs)

    # Force the recursive copy+delete path instead of a same-device rename.
    monkeypatch.setattr(os, "rename", lambda *a, **k: (_ for _ in ()).throw(OSError(errno.EXDEV, "cross-device")))
    monkeypatch.setattr(os, "rmdir", fake_rmdir)
    worker = CopyMoveWorker([str(src_dir)], str(dest_dir), move=True)
    ok, msg = _run(qtbot, worker)

    assert ok is False
    assert str(src_dir) in msg
    assert (dest_dir / "folder" / "a.txt").read_text() == "a"


def test_move_leaves_non_empty_source_dir_quietly(tmp_path) -> None:
    """A non-empty source keeps skipped children; that alone is not a new error."""
    src_dir = tmp_path / "folder"
    src_dir.mkdir()
    (src_dir / "kept.txt").write_text("k")
    worker = CopyMoveWorker([], str(tmp_path), move=True)

    worker._remove_moved_source_dir(str(src_dir))

    assert worker._errors == []
    assert src_dir.exists()


def test_stream_copy_vfs_read_error_reports_failure(monkeypatch) -> None:
    VFSManager.reset_instance()
    vm = VFSManager.get_instance()
    src_fs, clean_src = vm.get_fs("memory:///fail_src/data.txt")
    src_fs.pipe(clean_src, b"payload")

    real_open = MemoryFileSystem.open

    def failing_open(self, path, mode="rb", *args, **kwargs):
        if "r" in mode and path.rstrip("/").endswith("fail_src/data.txt"):
            raise OSError(errno.EIO, "remote read failed")
        return real_open(self, path, mode, *args, **kwargs)

    monkeypatch.setattr(MemoryFileSystem, "open", failing_open)
    worker = StreamCopyWorker(sources=["memory:///fail_src/data.txt"], dest_dir="memory:///fail_dst")
    completed: list[tuple[bool, str]] = []
    worker.operation_completed.connect(lambda ok, msg: completed.append((ok, msg)))

    worker.run()

    assert completed and completed[-1][0] is False
    dst_fs, clean_dst = vm.get_fs("memory:///fail_dst/data.txt")
    assert not dst_fs.exists(clean_dst)
