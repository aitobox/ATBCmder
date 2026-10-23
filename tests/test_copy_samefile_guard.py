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
