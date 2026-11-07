"""Regression tests for issue #157: StreamCopyWorker data-safety and conflict handling."""

from __future__ import annotations

import uuid
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fsspec.implementations.local import LocalFileSystem
from fsspec.implementations.memory import MemoryFileSystem

import atbcmder.core.stream_copy_worker as scw
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.stream_copy_worker import CancelledError, StreamCopyWorker, stream_copy_file
from atbcmder.vfs.vfs_manager import CloudVFSAdapter, VFSManager


@pytest.fixture(autouse=True)
def _fresh_vfs() -> None:
    VFSManager.reset_instance()


def _mem_root() -> str:
    return f"/sc157_{uuid.uuid4().hex[:8]}"


def _run(worker: StreamCopyWorker) -> tuple[list[tuple[bool, str]], list[tuple[str, str]]]:
    finished: list[tuple[bool, str]] = []
    conflicts: list[tuple[str, str]] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    worker.conflict_detected.connect(lambda s, d: (conflicts.append((s, d)), worker.wake_for_conflict("cancel")))
    worker.run()
    return finished, conflicts


def _failing_copy(*args: object, **kwargs: object) -> None:
    raise OSError("simulated transfer failure")


# --- 1. Pre-existing target is never deleted on failure/cancel ---------------------------

def test_failed_overwrite_to_local_preserves_existing_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _mem_root()
    MemoryFileSystem().pipe(f"{root}/file.txt", b"new")
    target = tmp_path / "file.txt"
    target.write_bytes(b"original")
    monkeypatch.setattr(scw, "stream_copy_file", _failing_copy)

    worker = StreamCopyWorker(
        [f"memory://{root}/file.txt"], str(tmp_path),
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
    )
    finished, _ = _run(worker)

    assert finished and finished[-1][0] is False
    assert target.read_bytes() == b"original"


def test_failed_overwrite_on_remote_preserves_existing_target(monkeypatch: pytest.MonkeyPatch) -> None:
    root = _mem_root()
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/file.txt", b"new")
    mem.pipe(f"{root}/dst/file.txt", b"original")
    monkeypatch.setattr(scw, "stream_copy_file", _failing_copy)

    worker = StreamCopyWorker(
        [f"memory://{root}/src/file.txt"], f"memory://{root}/dst",
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
    )
    finished, _ = _run(worker)

    assert finished[-1][0] is False
    assert mem.cat(f"{root}/dst/file.txt") == b"original"


def test_failed_new_remote_target_partial_is_removed() -> None:
    root = _mem_root()
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/dst/partial.txt", b"partial")
    worker = StreamCopyWorker([], f"memory://{root}/dst")

    worker._remove_incomplete_copy(mem, mem, f"{root}/dst/partial.txt", src_path=f"{root}/src/partial.txt")

    assert not mem.exists(f"{root}/dst/partial.txt")


def _cloud_adapter(download: object) -> CloudVFSAdapter:
    driver = MagicMock()
    driver.stat.return_value = None
    driver.last_error = "boom"
    driver.download.side_effect = download
    return CloudVFSAdapter(driver)


def test_failed_cloud_download_preserves_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "doc.txt"
    target.write_bytes(b"original")

    def fake_download(remote: str, local: str, progress_callback: object = None) -> bool:
        assert local != str(target)  # must be staged, never written in place
        Path(local).write_bytes(b"part")
        return False

    with pytest.raises(OSError):
        stream_copy_file(_cloud_adapter(fake_download), "/doc.txt", LocalFileSystem(), str(target))

    assert target.read_bytes() == b"original"
    assert [p.name for p in tmp_path.iterdir()] == ["doc.txt"]  # no .atbtmp left behind


def test_cancelled_cloud_download_preserves_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "doc.txt"
    target.write_bytes(b"original")

    def fake_download(remote: str, local: str, progress_callback: object = None) -> bool:
        Path(local).write_bytes(b"part")
        if progress_callback:
            progress_callback(4, 100)
        return True

    def cancel(_: int) -> None:
        raise CancelledError()

    with pytest.raises(CancelledError):
        stream_copy_file(
            _cloud_adapter(fake_download), "/doc.txt", LocalFileSystem(), str(target), progress_callback=cancel,
        )

    assert target.read_bytes() == b"original"
    assert [p.name for p in tmp_path.iterdir()] == ["doc.txt"]


def test_successful_cloud_download_replaces_target(tmp_path: Path) -> None:
    target = tmp_path / "doc.txt"
    target.write_bytes(b"original")

    def fake_download(remote: str, local: str, progress_callback: object = None) -> bool:
        Path(local).write_bytes(b"fresh")
        return True

    stream_copy_file(_cloud_adapter(fake_download), "/doc.txt", LocalFileSystem(), str(target))

    assert target.read_bytes() == b"fresh"
    assert [p.name for p in tmp_path.iterdir()] == ["doc.txt"]


# --- 3. Conflict modes resolve without blocking on the UI ---------------------------------

def test_rename_copied_mode_writes_new_name_without_prompt() -> None:
    root = _mem_root()
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/a.txt", b"new")
    mem.pipe(f"{root}/dst/a.txt", b"old")

    worker = StreamCopyWorker(
        [f"memory://{root}/src/a.txt"], f"memory://{root}/dst",
        options=CopyOptions(conflict_file=ConflictMode.RENAME_COPIED),
    )
    finished, conflicts = _run(worker)

    assert conflicts == []
    assert finished[-1][0] is True
    assert mem.cat(f"{root}/dst/a.txt") == b"old"
    assert mem.cat(f"{root}/dst/a (1).txt") == b"new"


def test_auto_rename_target_mode_moves_existing_aside_without_prompt() -> None:
    root = _mem_root()
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/a.txt", b"new")
    mem.pipe(f"{root}/dst/a.txt", b"old")

    worker = StreamCopyWorker(
        [f"memory://{root}/src/a.txt"], f"memory://{root}/dst",
        options=CopyOptions(conflict_file=ConflictMode.AUTO_RENAME_TARGET),
    )
    finished, conflicts = _run(worker)

    assert conflicts == []
    assert finished[-1][0] is True
    assert mem.cat(f"{root}/dst/a.txt") == b"new"
    assert mem.cat(f"{root}/dst/a (1).txt") == b"old"


# --- 4. Per-file errors in a directory transfer are reported as failure -------------------

def test_directory_copy_with_failed_file_reports_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    root = _mem_root()
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/dir/ok.txt", b"ok")
    mem.pipe(f"{root}/src/dir/bad.txt", b"bad")
    real_copy = scw.stream_copy_file

    def flaky_copy(src_fs: object, src_path: str, *args: object, **kwargs: object) -> None:
        if src_path.endswith("bad.txt"):
            raise OSError("simulated failure")
        real_copy(src_fs, src_path, *args, **kwargs)

    monkeypatch.setattr(scw, "stream_copy_file", flaky_copy)
    completed: list[tuple[bool, str]] = []
    worker = StreamCopyWorker([f"memory://{root}/src/dir"], f"memory://{root}/dst")
    worker.operation_completed.connect(lambda ok, msg: completed.append((ok, msg)))
    finished, _ = _run(worker)

    assert completed == [(False, finished[-1][1])]
    assert finished[-1][0] is False
    assert "1" in finished[-1][1]
    assert mem.cat(f"{root}/dst/dir/ok.txt") == b"ok"


# --- 5. Same-backend identity and copy-into-descendant guard ------------------------------

def test_copy_directory_into_own_subdirectory_is_rejected() -> None:
    root = _mem_root()
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/dir/inner/f.txt", b"x")

    worker = StreamCopyWorker([f"memory://{root}/dir"], f"memory://{root}/dir/inner")
    finished, _ = _run(worker)

    assert finished[-1][0] is False
    assert not mem.exists(f"{root}/dir/inner/dir")


def test_cloud_adapters_sharing_driver_are_same_backend() -> None:
    driver = MagicMock()
    a = CloudVFSAdapter(driver, skip_instance_cache=True)
    b = CloudVFSAdapter(driver, skip_instance_cache=True)
    assert a is not b

    assert StreamCopyWorker._is_self_or_descendant(a, "/dir", b, "/dir/sub/dir")
    assert StreamCopyWorker._is_same_target(a, "/f.txt", b, "/f.txt")
    other = CloudVFSAdapter(MagicMock(), skip_instance_cache=True)
    assert not StreamCopyWorker._is_self_or_descendant(a, "/dir", other, "/dir/sub")
