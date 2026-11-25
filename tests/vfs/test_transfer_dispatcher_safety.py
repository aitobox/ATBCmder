"""ProcessTransferWorker cancellation and folder-conflict IPC tests (issue #161)."""
from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.transfer_dispatcher import ProcessTransferWorker


def _collect_finished(worker: ProcessTransferWorker) -> list[tuple[bool, str]]:
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    return results


def test_cancel_before_run_never_spawns_child(tmp_path: Path) -> None:
    worker = ProcessTransferWorker([str(tmp_path / "a")], str(tmp_path / "b"))
    results = _collect_finished(worker)

    worker.cancel()
    with patch("atbcmder.core.transfer_dispatcher.subprocess.Popen") as popen:
        worker.run()

    popen.assert_not_called()
    assert results == [(False, "Cancelled")]


def test_cancel_while_popen_starting_stops_before_transfer(tmp_path: Path) -> None:
    worker = ProcessTransferWorker([str(tmp_path / "a")], str(tmp_path / "b"))
    results = _collect_finished(worker)

    fake_proc = MagicMock()
    fake_proc.poll.return_value = 0

    def slow_popen(*_args, **_kwargs):
        worker.cancel()  # arrives while self.process is still None
        return fake_proc

    with patch("atbcmder.core.transfer_dispatcher.subprocess.Popen", side_effect=slow_popen), \
            patch.object(worker, "_run_transfer") as run_transfer:
        worker.run()

    run_transfer.assert_not_called()
    assert results == [(False, "Cancelled")]


def test_cancel_before_start_command_is_sent_after_start(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("a")
    worker = ProcessTransferWorker([str(src)], str(tmp_path / "out"))
    results = _collect_finished(worker)
    real_write = None

    def run_transfer_with_early_cancel() -> None:
        nonlocal real_write
        stdin = worker.process.stdin
        real_write = stdin.write
        written: list[str] = []

        def recording_write(data: str) -> int:
            written.append(data)
            return real_write(data)

        stdin.write = recording_write
        worker.cancel()  # before "start" is written: must not reach the child first
        assert written == []
        ProcessTransferWorker._run_transfer(worker)
        assert '"start"' in written[0] and '"cancel"' in written[1]

    with patch.object(worker, "_run_transfer", side_effect=run_transfer_with_early_cancel):
        worker.run()

    assert results and results[-1][0] is False


def test_resolve_dir_conflict_writes_ipc_command() -> None:
    worker = ProcessTransferWorker(["/x"], "/y")
    proc = MagicMock()
    proc.poll.return_value = None
    worker.process = proc

    worker.resolve_dir_conflict("skip")

    written = proc.stdin.write.call_args[0][0]
    assert '"resolve_dir_conflict"' in written and '"skip"' in written
    worker.process = None


def _run_dir_conflict(tmp_path: Path, answer: str) -> tuple[list[tuple[str, str]], list[tuple[bool, str]], Path]:
    src = tmp_path / "src" / "folder"
    src.mkdir(parents=True)
    (src / "new.txt").write_text("new")
    dest_dir = tmp_path / "dest"
    (dest_dir / "folder").mkdir(parents=True)
    (dest_dir / "folder" / "old.txt").write_text("old")

    opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE, conflict_dir=ConflictMode.ASK)
    worker = ProcessTransferWorker([str(src)], str(dest_dir), options=opts)
    results = _collect_finished(worker)
    conflicts: list[tuple[str, str]] = []

    def on_dir_conflict(s: str, d: str) -> None:
        conflicts.append((s, d))
        worker.resolve_dir_conflict(answer)

    worker.dir_conflict_detected.connect(on_dir_conflict)
    # Watchdog: a lost IPC reply would otherwise block the child (and this test) forever.
    watchdog = threading.Timer(20.0, worker._cleanup_process)
    watchdog.start()
    try:
        worker.run()  # synchronous: signals are delivered directly in this thread
    finally:
        watchdog.cancel()
    return conflicts, results, dest_dir / "folder"


def test_dir_conflict_round_trip_merge(tmp_path: Path) -> None:
    conflicts, results, dest = _run_dir_conflict(tmp_path, "merge")

    assert len(conflicts) == 1
    assert results and results[-1][0] is True, results
    assert (dest / "new.txt").read_text() == "new"
    assert (dest / "old.txt").read_text() == "old"


def test_dir_conflict_round_trip_skip(tmp_path: Path) -> None:
    conflicts, results, dest = _run_dir_conflict(tmp_path, "skip")

    assert len(conflicts) == 1
    assert results and results[-1][0] is True, results
    assert not (dest / "new.txt").exists()
    assert (dest / "old.txt").read_text() == "old"


def test_dir_conflict_round_trip_cancel(tmp_path: Path) -> None:
    conflicts, results, dest = _run_dir_conflict(tmp_path, "cancel")

    assert len(conflicts) == 1
    assert results == [(False, "Cancelled")]
    assert not (dest / "new.txt").exists()
