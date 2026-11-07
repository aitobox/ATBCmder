"""Data-safety regression tests for NetworkTransferWorker (issue #161)."""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.vfs.base_network import RemoteEntry
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.session_cache import VFSSessionCache
from tests.test_network_transfer import MockVFS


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


@pytest.fixture
def vfs():
    instance = ContentVFS()
    instance.mkdir("/remote")
    with patch.object(VFSSessionCache, "get_or_connect", return_value=instance):
        yield instance


def _overwrite() -> CopyOptions:
    return CopyOptions(conflict_file=ConflictMode.OVERWRITE)


def _worker(sources: list[str], dest: str, move: bool = False) -> NetworkTransferWorker:
    # overwrite=True answers every conflict with "overwrite" (no blocking prompt).
    return NetworkTransferWorker(sources, dest, move=move, overwrite=True, options=_overwrite())


def _run(worker: NetworkTransferWorker) -> tuple[bool, str]:
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    return results[-1]


def _temps(vfs: ContentVFS) -> list[str]:
    return [p for p in vfs._fs if p.endswith(".atbtmp")]


def test_local_to_local_cancelled_overwrite_keeps_original(tmp_path: Path) -> None:
    src = tmp_path / "src.bin"
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    src.write_bytes(b"N" * (512 * 1024))
    (dest_dir / "src.bin").write_bytes(b"ORIGINAL")

    worker = _worker([str(src)], str(dest_dir))
    worker._buffer_size = 16 * 1024
    original_emit = worker._emit_detailed_progress

    def cancel_on_progress(path: str) -> None:
        original_emit(path)
        if worker._bytes_copied > 0:
            worker.cancel()

    worker._emit_detailed_progress = cancel_on_progress
    worker.run()

    assert (dest_dir / "src.bin").read_bytes() == b"ORIGINAL"
    assert [p.name for p in dest_dir.iterdir()] == ["src.bin"]


def test_local_to_local_overwrite_replaces_content(tmp_path: Path) -> None:
    src = tmp_path / "src.txt"
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    src.write_text("new")
    (dest_dir / "src.txt").write_text("old content")

    ok, msg = _run(_worker([str(src)], str(dest_dir)))

    assert ok, msg
    assert (dest_dir / "src.txt").read_text() == "new"
    assert [p.name for p in dest_dir.iterdir()] == ["src.txt"]


def test_local_file_never_replaces_local_directory(tmp_path: Path) -> None:
    src = tmp_path / "item"
    src.write_text("file")
    dest_dir = tmp_path / "dest"
    (dest_dir / "item").mkdir(parents=True)
    (dest_dir / "item" / "keep.txt").write_text("keep")

    ok, _ = _run(_worker([str(src)], str(dest_dir)))

    assert not ok
    assert (dest_dir / "item" / "keep.txt").read_text() == "keep"


def test_local_copy_onto_itself_keeps_source(tmp_path: Path) -> None:
    src = tmp_path / "same.txt"
    src.write_text("precious")

    ok, msg = _run(_worker([str(src)], str(tmp_path)))

    assert not ok and "itself" in msg
    assert src.read_text() == "precious"


def test_local_to_vfs_failed_overwrite_keeps_remote_original(tmp_path: Path, vfs: ContentVFS) -> None:
    src = tmp_path / "doc.txt"
    src.write_text("new")
    vfs.put("/remote/doc.txt", b"ORIGINAL")
    vfs.fail_uploads = True

    ok, _ = _run(_worker([str(src)], "vfs://mock://user@host/remote"))

    assert not ok
    assert vfs.data["/remote/doc.txt"] == b"ORIGINAL"
    assert _temps(vfs) == []


def test_local_to_vfs_overwrite_replaces_remote(tmp_path: Path, vfs: ContentVFS) -> None:
    src = tmp_path / "doc.txt"
    src.write_text("new")
    vfs.put("/remote/doc.txt", b"ORIGINAL")

    ok, msg = _run(_worker([str(src)], "vfs://mock://user@host/remote"))

    assert ok, msg
    assert vfs.data["/remote/doc.txt"] == b"new"
    assert _temps(vfs) == []


def test_local_to_vfs_fresh_upload_has_no_temp(tmp_path: Path, vfs: ContentVFS) -> None:
    src = tmp_path / "fresh.txt"
    src.write_text("fresh")

    ok, msg = _run(NetworkTransferWorker([str(src)], "vfs://mock://user@host/remote", options=_overwrite()))

    assert ok, msg
    assert vfs.data["/remote/fresh.txt"] == b"fresh"
    assert _temps(vfs) == []


def test_same_vfs_move_onto_itself_keeps_source(vfs: ContentVFS) -> None:
    vfs.put("/remote/file.txt", b"precious")

    ok, msg = _run(_worker(["vfs://mock://user@host/remote/file.txt"], "vfs://mock://user@host/remote", move=True))

    assert not ok and "itself" in msg
    assert vfs.data["/remote/file.txt"] == b"precious"


def test_same_vfs_copy_onto_itself_keeps_source(vfs: ContentVFS) -> None:
    vfs.put("/remote/file.txt", b"precious")

    ok, msg = _run(_worker(["vfs://mock://user@host/remote/file.txt"], "vfs://mock://user@host/remote"))

    assert not ok and "itself" in msg
    assert vfs.data["/remote/file.txt"] == b"precious"
