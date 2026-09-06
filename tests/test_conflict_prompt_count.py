import errno
import os
import unittest.mock as mock
import pytest

from atbcmder.worker.io_engine import ProcessIOEngine
from atbcmder.core.copy_options import CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker


def test_io_engine_cross_device_move_prompts_once(tmp_path):
    """When moving a file across devices (EXDEV) and target exists, conflict prompt must be called exactly ONCE."""
    src = tmp_path / "src.txt"
    dest = tmp_path / "dest.txt"
    src.write_text("new content from src")
    dest.write_text("old content in dest")

    prompt_count = 0

    def on_conflict(s, d):
        nonlocal prompt_count
        prompt_count += 1
        engine.resolution = "overwrite"

    engine = ProcessIOEngine(on_conflict=on_conflict)

    def fake_rename(s, d):
        # Simulate cross-device link error
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    with mock.patch("os.rename", side_effect=fake_rename):
        ok, msg = engine.copy_path(str(src), str(dest), CopyOptions(), is_move=True)

    assert ok is True
    assert dest.read_text() == "new content from src"
    assert not src.exists()
    assert prompt_count == 1, f"Expected conflict prompt to be called 1 time, but was called {prompt_count} times"


def test_copy_move_worker_cross_device_move_prompts_once(qtbot, tmp_path):
    """CopyMoveWorker moving a file across devices (EXDEV) with conflict must emit conflict_detected exactly ONCE."""
    src = tmp_path / "src.txt"
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    dest = dest_dir / "src.txt"

    src.write_text("new content from src")
    dest.write_text("old content in dest")

    prompt_count = 0
    worker = CopyMoveWorker([str(src)], str(dest_dir), move=True)

    def on_conflict(s, d):
        nonlocal prompt_count
        prompt_count += 1
        worker.resolve_conflict("overwrite")

    worker.conflict_detected.connect(on_conflict)

    def fake_rename(s, d):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    with mock.patch("os.rename", side_effect=fake_rename):
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()

    assert dest.read_text() == "new content from src"
    assert not src.exists()
    assert prompt_count == 1, f"Expected conflict prompt to be called 1 time, but was called {prompt_count} times"


def test_copy_move_worker_copy_prompts_once(qtbot, tmp_path):
    """CopyMoveWorker copying a file with conflict must emit conflict_detected exactly ONCE."""
    src = tmp_path / "src.txt"
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    dest = dest_dir / "src.txt"

    src.write_text("new content from src")
    dest.write_text("old content in dest")

    prompt_count = 0
    worker = CopyMoveWorker([str(src)], str(dest_dir), move=False)

    def on_conflict(s, d):
        nonlocal prompt_count
        prompt_count += 1
        worker.resolve_conflict("overwrite")

    worker.conflict_detected.connect(on_conflict)

    with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
        worker.start()
    assert blocker.args[0] is True
    worker.wait()

    assert dest.read_text() == "new content from src"
    assert src.exists()
    assert prompt_count == 1, f"Expected conflict prompt to be called 1 time, but was called {prompt_count} times"


def test_io_engine_cross_device_move_no_conflict_zero_prompts(tmp_path):
    """When moving a file across devices (EXDEV) and target does NOT exist, 0 conflict prompts."""
    src = tmp_path / "src.txt"
    dest = tmp_path / "dest.txt"
    src.write_text("content from src")

    prompt_count = 0

    def on_conflict(s, d):
        nonlocal prompt_count
        prompt_count += 1
        engine.resolution = "overwrite"

    engine = ProcessIOEngine(on_conflict=on_conflict)

    def fake_rename(s, d):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    with mock.patch("os.rename", side_effect=fake_rename):
        ok, msg = engine.copy_path(str(src), str(dest), CopyOptions(), is_move=True)

    assert ok is True
    assert dest.read_text() == "content from src"
    assert not src.exists()
    assert prompt_count == 0


def test_io_engine_cross_device_move_skip(tmp_path):
    """When user chooses skip, conflict prompt is called once, file is not overwritten, source remains."""
    src = tmp_path / "src.txt"
    dest = tmp_path / "dest.txt"
    src.write_text("new content from src")
    dest.write_text("old content in dest")

    prompt_count = 0

    def on_conflict(s, d):
        nonlocal prompt_count
        prompt_count += 1
        engine.resolution = "skip"

    engine = ProcessIOEngine(on_conflict=on_conflict)

    def fake_rename(s, d):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    with mock.patch("os.rename", side_effect=fake_rename):
        ok, msg = engine.copy_path(str(src), str(dest), CopyOptions(), is_move=True)

    assert ok is True
    assert dest.read_text() == "old content in dest"
    assert src.exists()
    assert prompt_count == 1


def test_io_engine_directory_move_merges_without_dir_conflict(tmp_path):
    """When moving directory across devices into existing directory, the directory itself does NOT prompt; only conflicting files do."""
    src_dir = tmp_path / "src_dir"
    src_dir.mkdir()
    (src_dir / "file.txt").write_text("new file content")

    dest_dir = tmp_path / "dest_dir"
    dest_dir.mkdir()
    (dest_dir / "file.txt").write_text("old file content")

    conflicts = []

    def on_conflict(s, d):
        conflicts.append((s, d))
        engine.resolution = "overwrite"

    engine = ProcessIOEngine(on_conflict=on_conflict)

    def fake_rename(s, d):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    with mock.patch("os.rename", side_effect=fake_rename):
        ok, msg = engine.copy_path(str(src_dir), str(dest_dir), CopyOptions(), is_move=True)

    assert ok is True
    assert (dest_dir / "file.txt").read_text() == "new file content"
    # Directory itself must NOT have prompted conflict; only file.txt prompted
    assert len(conflicts) == 1
    assert os.path.basename(conflicts[0][0]) == "file.txt"
