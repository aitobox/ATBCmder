import os
import tempfile
from atbcmder.worker.io_engine import ProcessIOEngine
from atbcmder.core.copy_options import CopyOptions

def test_io_engine_file_copy(tmp_path):
    src = tmp_path / "source.bin"
    dest = tmp_path / "dest.bin"
    src.write_bytes(b"A" * 100000)

    progress_reports = []
    def on_progress(file_path, bytes_done, total_bytes):
        progress_reports.append((bytes_done, total_bytes))

    engine = ProcessIOEngine(on_progress=on_progress, low_impact=True)
    success, msg = engine.copy_file(str(src), str(dest), CopyOptions())

    assert success is True
    assert dest.read_bytes() == b"A" * 100000
    assert len(progress_reports) > 0


def test_io_engine_directory_copy(tmp_path):
    src_dir = tmp_path / "source_dir"
    src_dir.mkdir()
    sub_dir = src_dir / "subdir"
    sub_dir.mkdir()
    (src_dir / "f1.txt").write_text("hello 1")
    (sub_dir / "f2.txt").write_text("hello 2")

    dest_dir = tmp_path / "dest_target"

    engine = ProcessIOEngine(low_impact=True)
    success, msg = engine.copy_path(str(src_dir), str(dest_dir / "source_dir"), CopyOptions())

    assert success is True, f"Copy failed: {msg}"
    assert (dest_dir / "source_dir" / "f1.txt").read_text() == "hello 1"
    assert (dest_dir / "source_dir" / "subdir" / "f2.txt").read_text() == "hello 2"

