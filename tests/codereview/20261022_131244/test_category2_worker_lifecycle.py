"""Regression tests for sync-worker cancellation and QThread lifecycle."""
from __future__ import annotations

import threading
import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent

from atbcmder.ui.sync_dirs_dlg import (
    OP_COPY_RIGHT,
    OP_DELETE_RIGHT,
    SyncCompareWorker,
    SyncDiffItem,
    SyncDirsDialog,
    SyncExecuteWorker,
)


@pytest.fixture()
def twin_dirs(tmp_path: Path) -> tuple[Path, Path]:
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    return left, right


def test_cancel_interrupts_overwrite_confirmation_wait(twin_dirs) -> None:
    left, right = twin_dirs
    source = left / "file.txt"
    target = right / "file.txt"
    source.write_text("new data")
    target.write_text("old data")
    diff = SyncDiffItem("file.txt", OP_COPY_RIGHT, "copy", str(source), str(target))
    worker = SyncExecuteWorker([diff], str(left), str(right), confirm_overwrites=True)
    request_seen = threading.Event()
    pending_response_events: list[threading.Event] = []

    def leave_confirmation_pending(*args) -> None:
        pending_response_events.append(args[-2])
        request_seen.set()

    worker.request_overwrite_confirm.connect(
        leave_confirmation_pending, Qt.ConnectionType.DirectConnection
    )
    worker.start()
    stopped = False
    try:
        assert request_seen.wait(2)
        worker.cancel()
        stopped = worker.wait(700)
    finally:
        worker.cancel()
        for response_event in pending_response_events:
            response_event.set()
        if worker.isRunning():
            worker.wait(2000)

    assert stopped
    assert target.read_text() == "old data"


def test_cancel_during_chunked_copy_preserves_existing_destination(twin_dirs) -> None:
    left, right = twin_dirs
    source = left / "large.bin"
    target = right / "large.bin"
    source.write_bytes(b"x" * (32 * 1024 * 1024))
    target.write_text("keep this until the copy is complete")
    diff = SyncDiffItem("large.bin", OP_COPY_RIGHT, "copy", str(source), str(target))
    worker = SyncExecuteWorker([diff], str(left), str(right))
    progress_seen = threading.Event()

    def cancel_after_first_chunk(*_args) -> None:
        progress_seen.set()
        worker.cancel()

    worker.progress_bytes.connect(cancel_after_first_chunk)
    results = []
    worker.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    worker.run()

    assert progress_seen.is_set()
    assert target.read_text() == "keep this until the copy is complete"
    assert not list(right.glob(".atbcmder-sync-*"))
    assert results and results[0][0] is False


def test_cancel_during_chunked_content_compare_returns_no_partial_result(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "large.bin").write_bytes(b"a" * (24 * 1024 * 1024))
    (right / "large.bin").write_bytes(b"a" * (24 * 1024 * 1024))
    worker = SyncCompareWorker(str(left), str(right), True, True, False)
    progressed = threading.Event()

    def cancel_after_first_chunk(*_args) -> None:
        progressed.set()
        worker.cancel()

    worker.progress_bytes.connect(cancel_after_first_chunk, Qt.ConnectionType.DirectConnection)
    results = []
    worker.finished_compare.connect(results.append)
    worker.run()

    assert progressed.is_set()
    assert results == [[]]


@pytest.mark.parametrize("change_stage", ["confirmation", "copy"])
def test_destination_change_during_copy_work_is_preserved(twin_dirs, change_stage: str) -> None:
    left, right = twin_dirs
    source = left / "large.bin"
    target = right / "large.bin"
    source.write_bytes(b"s" * (4 * 1024 * 1024))
    target.write_text("old destination")
    os.utime(source, (1_700_001_000, 1_700_001_000))
    os.utime(target, (1_700_000_000, 1_700_000_000))
    comparer = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    diff = next(item for item in captured[0] if item.rel_path == "large.bin")
    worker = SyncExecuteWorker([diff], str(left), str(right), confirm_overwrites=change_stage == "confirmation")
    external_update = "changed while sync waited or copied"

    if change_stage == "confirmation":
        def update_during_confirmation(src, dst, src_size, src_mtime, dst_size, dst_mtime, event, response):
            target.write_text(external_update)
            response[0] = "overwrite"
            event.set()

        worker.request_overwrite_confirm.connect(
            update_during_confirmation, Qt.ConnectionType.DirectConnection
        )
    else:
        changed = threading.Event()

        def update_during_copy(*_args) -> None:
            if not changed.is_set():
                target.write_text(external_update)
                changed.set()

        worker.progress_bytes.connect(update_during_copy, Qt.ConnectionType.DirectConnection)

    results = []
    worker.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    worker.run()

    assert target.read_text() == external_update
    assert results and results[0] == (False, 1)


def test_copy_stops_if_destination_parent_becomes_external_symlink(twin_dirs) -> None:
    left, right = twin_dirs
    left_nested = left / "nested"
    right_nested = right / "nested"
    left_nested.mkdir()
    right_nested.mkdir()
    source = left_nested / "large.bin"
    target = right_nested / "large.bin"
    source.write_bytes(b"s" * (4 * 1024 * 1024))
    target.write_text("preserve original target")
    os.utime(source, (1_700_001_000, 1_700_001_000))
    os.utime(target, (1_700_000_000, 1_700_000_000))
    comparer = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    diff = next(item for item in captured[0] if item.rel_path == os.path.join("nested", "large.bin"))
    moved_tree = right.parent / "moved-tree"
    swapped = False

    def swap_parent_after_chunk(*_args) -> None:
        nonlocal swapped
        if not swapped:
            right_nested.rename(moved_tree)
            right_nested.symlink_to(moved_tree, target_is_directory=True)
            swapped = True

    worker = SyncExecuteWorker([diff], str(left), str(right))
    worker.progress_bytes.connect(swap_parent_after_chunk)
    results = []
    worker.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    worker.run()

    assert swapped
    assert (moved_tree / "large.bin").read_text() == "preserve original target"
    assert results and results[0] == (False, 1)


def test_recursive_delete_stops_if_parent_becomes_external_symlink(twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    target = right / "nested"
    target.mkdir()
    (target / "a.txt").write_text("first")
    (target / "b.txt").write_text("must survive")
    comparer = SyncCompareWorker(str(left), str(right), False, False, False, asymmetric=True)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    diff = next(item for item in captured[0] if item.rel_path == "nested")
    moved_tree = right.parent / "moved-tree"
    real_unlink = os.unlink
    swapped = False
    first_deleted: str | None = None

    def swap_after_first_unlink(path, *args, **kwargs):
        nonlocal swapped, first_deleted
        result = real_unlink(path, *args, **kwargs)
        if (
            not swapped
            and kwargs.get("dir_fd") is not None
            and os.path.basename(os.fspath(path)).startswith(".atbcmder-sync-delete-")
        ):
            first_deleted = os.path.basename(os.fspath(path))
            target.rename(moved_tree)
            target.symlink_to(moved_tree, target_is_directory=True)
            swapped = True
        return result

    monkeypatch.setattr(os, "unlink", swap_after_first_unlink)
    worker = SyncExecuteWorker([diff], str(left), str(right))
    monkeypatch.setattr(worker, "_supports_dir_fd", lambda: True)
    results = []
    worker.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    worker.run()

    assert swapped
    remaining = {path.name for path in moved_tree.iterdir()}
    assert len(remaining) == 1
    assert remaining != {first_deleted}
    assert results and results[0] == (False, 1)


def test_cancel_during_recursive_delete_stops_after_current_entry(twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    target = right / "tree"
    target.mkdir()
    for name in ("a.txt", "b.txt", "c.txt"):
        (target / name).write_text(name)
    diff = SyncDiffItem(
        "tree", OP_DELETE_RIGHT, "delete", str(left / "tree"), str(target), is_directory=True
    )
    worker = SyncExecuteWorker([diff], str(left), str(right))
    real_unlink = os.unlink
    deleted_once = False

    def cancel_after_first(path, *args, **kwargs):
        nonlocal deleted_once
        real_unlink(path, *args, **kwargs)
        if (
            not deleted_once
            and kwargs.get("dir_fd") is not None
            and os.path.basename(os.fspath(path)).startswith(".atbcmder-sync-delete-")
        ):
            deleted_once = True
            worker.cancel()

    monkeypatch.setattr(os, "unlink", cancel_after_first)
    monkeypatch.setattr(worker, "_supports_dir_fd", lambda: True)
    results = []
    worker.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    worker.run()

    assert deleted_once
    assert target.is_dir()
    assert list(target.iterdir())
    assert results and results[0][0] is False


def test_close_does_not_wait_for_a_running_worker_or_destroy_it(qtbot, twin_dirs) -> None:
    class RunningWorker:
        def __init__(self) -> None:
            self.cancelled = False

        def isRunning(self) -> bool:
            return True

        def cancel(self) -> None:
            self.cancelled = True

    left, right = twin_dirs
    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    worker = RunningWorker()
    dlg.comp_worker = worker
    event = QCloseEvent()

    try:
        dlg.closeEvent(event)
        assert worker.cancelled
        assert event.isAccepted() is False
        assert dlg._pending_close_result is not None
    finally:
        dlg.comp_worker = None


def test_worker_finish_cleanup_timer_is_owned_by_dialog(qtbot, twin_dirs) -> None:
    left, right = twin_dirs
    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    timer = dlg._worker_finalize_timer

    dlg._on_worker_thread_finished()
    dlg._on_worker_thread_finished()

    assert timer.parent() is dlg
    assert timer.isSingleShot()
    assert timer.isActive()
    dlg.close()
    qtbot.wait(10)
