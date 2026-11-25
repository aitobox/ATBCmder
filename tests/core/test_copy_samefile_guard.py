import os
import tempfile
import pytest
from atbcmder.worker.io_engine import ProcessIOEngine
from atbcmder.core.copy_options import CopyOptions, ConflictMode
from atbcmder.core.stream_copy_worker import stream_copy_file
from fsspec.implementations.local import LocalFileSystem


def test_process_io_engine_copy_file_onto_itself():
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"CRITICAL DATA TO PRESERVE")
        path = f.name

    try:
        engine = ProcessIOEngine()
        opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE)
        ok, msg = engine.copy_file(path, path, opts)
        assert not ok
        assert "Cannot copy file" in msg or "onto itself" in msg

        with open(path, "rb") as f_check:
            assert f_check.read() == b"CRITICAL DATA TO PRESERVE"
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_process_io_engine_copy_path_onto_itself():
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"PRESERVE THIS AS WELL")
        path = f.name

    try:
        engine = ProcessIOEngine()
        opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE)
        ok, msg = engine.copy_path(path, path, opts)
        # Should not succeed in overwriting itself to 0 bytes
        with open(path, "rb") as f_check:
            assert f_check.read() == b"PRESERVE THIS AS WELL"
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_stream_copy_file_onto_itself():
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"STREAM COPY DATA")
        path = f.name

    try:
        fs = LocalFileSystem()
        with pytest.raises(OSError, match="Cannot copy file .* onto itself"):
            stream_copy_file(fs, path, fs, path)

        with open(path, "rb") as f_check:
            assert f_check.read() == b"STREAM COPY DATA"
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_stream_copy_file_onto_itself_with_translated_message(monkeypatch):
    """Guard must not depend on the (translatable) message text."""
    from atbcmder.core import stream_copy_worker

    monkeypatch.setattr(stream_copy_worker, "tr", lambda s: "无法将文件复制到自身 '%s'")
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"STREAM COPY DATA")
        path = f.name
    try:
        fs = LocalFileSystem()
        with pytest.raises(OSError):
            stream_copy_file(fs, path, fs, path)
        with open(path, "rb") as f_check:
            assert f_check.read() == b"STREAM COPY DATA"
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_stream_copy_cross_fs_same_path_and_incomplete_cleanup_guard(tmp_path):
    from fsspec.implementations.memory import MemoryFileSystem
    from atbcmder.core.stream_copy_worker import StreamCopyWorker

    local_f = tmp_path / "same_name.txt"
    local_f.write_bytes(b"LOCAL_PRECIOUS")
    local_fs = LocalFileSystem()
    mem_fs = MemoryFileSystem()

    # Cross-FS (local vs remote VFS) sharing the same path string is NOT the same file
    assert StreamCopyWorker._is_same_target(local_fs, str(local_f), mem_fs, str(local_f)) is False
    assert StreamCopyWorker._is_same_target(mem_fs, str(local_f), local_fs, str(local_f)) is False

    # Same local file IS detected and _remove_incomplete_copy refuses to delete it
    assert StreamCopyWorker._is_same_target(local_fs, str(local_f), local_fs, str(local_f)) is True
    worker = StreamCopyWorker([str(local_f)], str(tmp_path))
    worker._remove_incomplete_copy(local_fs, local_fs, str(local_f), src_path=str(local_f))
    assert local_f.exists() and local_f.read_bytes() == b"LOCAL_PRECIOUS"

