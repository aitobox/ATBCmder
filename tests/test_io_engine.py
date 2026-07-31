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
