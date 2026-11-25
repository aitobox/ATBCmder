import os
import time
from atbcmder.core.transfer_dispatcher import should_use_process_worker, ProcessTransferWorker


def test_full_isolated_transfer_flow(tmp_path, qtbot):
    src_file = tmp_path / "big_sample.mkv"
    src_file.write_bytes(b"Z" * 10 * 1024 * 1024)
    dest_dir = tmp_path / "destination"
    dest_dir.mkdir()

    worker = ProcessTransferWorker(
        sources=[str(src_file)],
        dest_dir=str(dest_dir),
        low_impact=True,
    )

    finished_results = []
    worker.finished.connect(lambda ok, msg: finished_results.append((ok, msg)))

    try:
        with qtbot.waitSignal(worker.finished, timeout=10000):
            worker.start()

        # Wait for QThread to exit fully before the test's local `worker` reference
        # is dropped. Without this wait, Python can GC the QThread while its OS
        # thread is still winding down, causing a Qt abort (SIGABRT / exit -6).
        worker.wait(5000)

        assert len(finished_results) == 1
        assert finished_results[0][0] is True
        copied_file = dest_dir / "big_sample.mkv"
        assert copied_file.exists()
        assert copied_file.stat().st_size == 10 * 1024 * 1024
    finally:
        from atbcmder.utils.qt_utils import safe_qthread_cleanup
        safe_qthread_cleanup(worker, wait_ms=5000)

