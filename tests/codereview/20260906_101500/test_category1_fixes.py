import os
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtCore import Qt, QObject, Signal

from atbcmder.core.file_ops import CopyMoveWorker, CopyOptions, ConflictMode
from atbcmder.core.transfer_queue import TransferQueue, TransferTask, TransferQueueManager


def test_samefile_copy_prevention(qtbot, tmp_path):
    """Ensure copying a file onto itself never truncates to 0 bytes."""
    f = tmp_path / "original.txt"
    f.write_text("critical user content")

    worker = CopyMoveWorker([str(f)], str(tmp_path), move=False)
    with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
        worker.start()

    success, message = blocker.args
    assert not success
    assert "Cannot copy file" in message or "onto itself" in message
    # Most critical assertion: file content must NOT have been wiped/truncated to 0 bytes!
    assert f.read_text() == "critical user content"


def test_samefile_copy_auto_rename(qtbot, tmp_path):
    """Ensure copying a file into its own folder with RENAME_COPIED creates (1) copy without overwriting."""
    f = tmp_path / "original.txt"
    f.write_text("important content")

    options = CopyOptions()
    options.conflict_file = ConflictMode.RENAME_COPIED

    worker = CopyMoveWorker([str(f)], str(tmp_path), move=False, options=options)
    with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
        worker.start()

    success, message = blocker.args
    assert success
    assert f.read_text() == "important content"

    renamed_file = tmp_path / "original (1).txt"
    assert renamed_file.exists()
    assert renamed_file.read_text() == "important content"


def test_recursive_directory_cycle_prevention(qtbot, tmp_path):
    """Ensure copying a directory into its own child directory stops safely without infinite loop."""
    parent_dir = tmp_path / "mydir"
    parent_dir.mkdir()
    (parent_dir / "child.txt").write_text("hello")

    sub_target = parent_dir / "nested" / "deep"

    worker = CopyMoveWorker([str(parent_dir)], str(sub_target), move=False)
    with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
        worker.start()

    success, message = blocker.args
    assert not success
    assert "Cannot copy directory" in message or "into itself" in message


def test_recursive_child_conflict_mode_skip(qtbot, tmp_path):
    """Ensure child files inside directories honor ConflictMode.SKIP instead of blindly overwriting."""
    src_dir = tmp_path / "src_dir"
    src_dir.mkdir()
    (src_dir / "nested.txt").write_text("source content")

    dst_dir = tmp_path / "dst_dir"
    dst_dir.mkdir()
    (dst_dir / "nested.txt").write_text("destination content to preserve")

    options = CopyOptions()
    options.conflict_file = ConflictMode.SKIP

    # Copy src_dir into dst_dir
    worker = CopyMoveWorker([str(src_dir)], str(dst_dir), move=False, options=options)
    with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
        worker.start()

    # The file nested.txt inside dst_dir/src_dir or directly in dst_dir:
    # If copying src_dir into dst_dir, dest is dst_dir/src_dir/nested.txt.
    # If dst_dir/src_dir/nested.txt already exists:
    target_nested = dst_dir / "src_dir" / "nested.txt"
    target_nested.parent.mkdir(parents=True, exist_ok=True)
    target_nested.write_text("pre-existing child content")

    worker2 = CopyMoveWorker([str(src_dir)], str(dst_dir), move=False, options=options)
    with qtbot.waitSignal(worker2.finished, timeout=5000) as blocker:
        worker2.start()

    assert target_nested.read_text() == "pre-existing child content"


def test_transfer_queue_conflict_signal_and_no_deadlock(qtbot, tmp_path):
    """Ensure TransferQueue propagates conflict_detected and avoids deadlocking on conflict."""
    src_file = tmp_path / "src.txt"
    src_file.write_text("src")

    dst_file = tmp_path / "dst.txt"
    dst_file.write_text("dst")

    # Destination is tmp_path, so target is tmp_path/src.txt.
    # To cause a conflict, create tmp_path/src.txt beforehand:
    target_file = tmp_path / "target_sub" / "src.txt"
    target_file.parent.mkdir(parents=True, exist_ok=True)
    target_file.write_text("target_original")

    task = TransferTask(
        sources=[str(src_file)],
        dest=str(target_file.parent),
        move=False,
    )

    queue = TransferQueue(queue_id=0)
    conflict_received = []

    def _handle_queue_conflict(t, s, d):
        conflict_received.append((t, s, d))
        # UI resolves by choosing skip
        if t.worker:
            t.worker.resolve_conflict("skip")

    queue.conflict_detected.connect(_handle_queue_conflict)

    with qtbot.waitSignal(queue.task_finished, timeout=5000) as blocker:
        queue.enqueue(task)

    t, success, message = blocker.args
    assert len(conflict_received) == 1
    assert conflict_received[0][1] == str(src_file)
    assert target_file.read_text() == "target_original"  # preserved because we skipped
