"""Regression tests for issue #228: unreadable subtrees and special files in stream copy, sync
compare-by-content, and the transfer subprocess on stdin EOF."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from atbcmder.core.copy_options import CopyOptions
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.core.sync_dirs_workers import SyncCompareWorker
from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.worker.ipc_protocol import IPCMessageType, deserialize_ipc_message, serialize_ipc_message
from tests._paths import REPO_ROOT

pytestmark = pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs")

TIMEOUT = 15


@pytest.fixture(autouse=True)
def _fresh_vfs() -> None:
    VFSManager.reset_instance()


class _Hung(Exception):
    pass


def _run_with_timeout(target) -> None:
    """Run on the main thread (Qt signals stay direct) and fail instead of blocking forever."""

    def _alarm(signum, frame):  # noqa: ARG001
        raise _Hung("operation hung (special file was opened?)")

    previous = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(TIMEOUT)
    try:
        target()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _run_copy(sources: list[str], dest: str, *, move: bool = False) -> tuple[list, list[str]]:
    worker = StreamCopyWorker(sources, dest, is_move=move, options=CopyOptions())
    finished: list[tuple[bool, str]] = []
    failures: list[str] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    worker.operation_failed.connect(failures.append)
    _run_with_timeout(worker.run)
    return finished, failures


def test_fifo_in_tree_is_skipped_with_error_instead_of_hanging(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("hello")
    os.mkfifo(src / "pipe")
    dest = tmp_path / "dest"
    dest.mkdir()

    finished, failures = _run_copy([str(src)], str(dest))

    assert finished and finished[-1][0] is False
    assert (dest / "src" / "a.txt").read_text() == "hello"
    assert not (dest / "src" / "pipe").exists()
    assert any("pipe" in f for f in failures)


def test_move_with_fifo_keeps_the_source_tree(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("hello")
    os.mkfifo(src / "pipe")
    dest = tmp_path / "dest"
    dest.mkdir()

    finished, _ = _run_copy([str(src)], str(dest), move=True)

    assert finished and finished[-1][0] is False
    assert (src / "pipe").exists()
    assert not (src / "a.txt").exists()  # really moved
    assert (dest / "src" / "a.txt").read_text() == "hello"


def test_fifo_selected_directly_is_skipped(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    dest = tmp_path / "dest"
    dest.mkdir()

    finished, failures = _run_copy([str(tmp_path / "pipe")], str(dest))

    assert finished and finished[-1][0] is False
    assert failures


def test_symlink_to_file_is_still_copied(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "real.txt").write_text("data")
    (src / "link.txt").symlink_to(src / "real.txt")
    dest = tmp_path / "dest"
    dest.mkdir()

    finished, _ = _run_copy([str(src)], str(dest))

    assert finished == [(True, finished[-1][1])]
    assert (dest / "src" / "link.txt").read_text() == "data"


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root can read anything")
def test_unreadable_subdir_blocks_source_deletion_on_move(tmp_path: Path) -> None:
    src = tmp_path / "src"
    locked = src / "locked"
    locked.mkdir(parents=True)
    (locked / "secret.txt").write_text("keep me")
    (src / "a.txt").write_text("hello")
    dest = tmp_path / "dest"
    dest.mkdir()
    locked.chmod(0)
    try:
        finished, failures = _run_copy([str(src)], str(dest), move=True)
    finally:
        locked.chmod(0o755)

    assert finished and finished[-1][0] is False
    assert (locked / "secret.txt").read_text() == "keep me"
    assert any("locked" in f for f in failures)


def test_sync_compare_by_content_does_not_open_fifos(tmp_path: Path) -> None:
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    os.mkfifo(left / "pipe")
    os.mkfifo(right / "pipe")
    (left / "same.txt").write_text("x")
    (right / "same.txt").write_text("x")

    captured: list = []
    worker = SyncCompareWorker(
        left_dir=str(left), right_dir=str(right), recursive=True, by_content=True, ignore_date=True,
    )
    worker.finished_compare.connect(captured.append)
    _run_with_timeout(worker.run)

    assert len(captured) == 1


def test_files_equal_by_content_refuses_non_regular_files(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "p1")
    os.mkfifo(tmp_path / "p2")
    worker = SyncCompareWorker(
        left_dir=str(tmp_path), right_dir=str(tmp_path), recursive=False, by_content=True, ignore_date=True,
    )
    result: list[bool] = []
    _run_with_timeout(lambda: result.append(worker._files_equal_by_content(str(tmp_path / "p1"), str(tmp_path / "p2"))))
    assert result == [False]


def test_worker_process_cancels_on_stdin_eof_during_conflict_prompt(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("new")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "a.txt").write_text("old")

    env = dict(os.environ)
    src_root = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = src_root + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.Popen(
        [sys.executable, "-m", "atbcmder.worker.process_main"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", env=env,
    )
    try:
        start = {
            "cmd": "start", "sources": [str(src)], "dest": str(dest), "move": False,
            "options": CopyOptions().to_dict(),
        }
        proc.stdin.write(serialize_ipc_message(IPCMessageType.COMMAND, start))
        proc.stdin.flush()

        saw_conflict = False
        for line in proc.stdout:
            _, payload = deserialize_ipc_message(line)
            if payload.get("evt") == "conflict":
                saw_conflict = True
                break
        assert saw_conflict

        proc.stdin.close()  # the GUI went away while the prompt is pending
        proc.wait(timeout=TIMEOUT)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()

    assert (dest / "a.txt").read_text() == "old"


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root can read anything")
def test_copy_with_unreadable_subdir_reports_failure(tmp_path: Path) -> None:
    src = tmp_path / "src"
    locked = src / "locked"
    locked.mkdir(parents=True)
    (locked / "secret.txt").write_text("x")
    (src / "a.txt").write_text("hello")
    dest = tmp_path / "dest"
    dest.mkdir()
    locked.chmod(0)
    try:
        finished, failures = _run_copy([str(src)], str(dest))
    finally:
        locked.chmod(0o755)

    assert finished and finished[-1][0] is False
    assert (dest / "src" / "a.txt").read_text() == "hello"
    assert any("locked" in f for f in failures)


def test_untyped_backend_entries_are_still_copied() -> None:
    from atbcmder.core.stream_copy_worker import _copyable_file_info

    class _Fs:
        def isfile(self, path: str) -> bool:
            return path == "/f"

    assert _copyable_file_info(_Fs(), "/f", {"name": "/f"}) is True
    assert _copyable_file_info(_Fs(), "/x", {"name": "/x"}) is False
