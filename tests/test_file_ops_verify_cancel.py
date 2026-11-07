"""Regression tests: verified Move, and cancel while a directory conflict prompt is pending."""
from __future__ import annotations

import time

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker


def test_verified_move_file_succeeds(qtbot, tmp_path) -> None:
    src = tmp_path / "src" / "file.txt"
    dest_dir = tmp_path / "dest"
    src.parent.mkdir()
    dest_dir.mkdir()
    src.write_text("hello world")

    opts = CopyOptions(verify=True, verify_algorithm="sha256")
    worker = CopyMoveWorker([str(src)], str(dest_dir), move=True, options=opts)
    with qtbot.waitSignal(worker.finished, timeout=10000) as blocker:
        worker.start()
    worker.wait()
    assert blocker.args[0] is True, blocker.args[1]
    assert (dest_dir / "file.txt").read_text() == "hello world"
    assert not src.exists()


def test_verified_move_directory_succeeds(qtbot, tmp_path) -> None:
    src = tmp_path / "src" / "d"
    dest_dir = tmp_path / "dest"
    (src / "sub").mkdir(parents=True)
    dest_dir.mkdir()
    (src / "sub" / "a.txt").write_text("a")

    opts = CopyOptions(verify=True, verify_algorithm="md5")
    worker = CopyMoveWorker([str(src)], str(dest_dir), move=True, options=opts)
    with qtbot.waitSignal(worker.finished, timeout=10000) as blocker:
        worker.start()
    worker.wait()
    assert blocker.args[0] is True, blocker.args[1]
    assert (dest_dir / "d" / "sub" / "a.txt").read_text() == "a"


def test_cancel_wakes_pending_directory_conflict(qtbot, tmp_path) -> None:
    src = tmp_path / "src" / "d"
    dest_dir = tmp_path / "dest"
    src.mkdir(parents=True)
    (src / "a.txt").write_text("a")
    (dest_dir / "d").mkdir(parents=True)  # triggers a directory conflict

    opts = CopyOptions(conflict_dir=ConflictMode.ASK)
    worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
    with qtbot.waitSignal(worker.dir_conflict_detected, timeout=5000):
        worker.start()
    started = time.monotonic()
    worker.cancel()
    assert worker.wait(5000), "worker still blocked after cancel()"
    assert time.monotonic() - started < 5


def test_cross_device_verified_move_preserves_source_on_mismatch(qtbot, tmp_path, monkeypatch) -> None:
    import errno
    import os as _os

    src = tmp_path / "src" / "important.txt"
    dest_dir = tmp_path / "dest"
    src.parent.mkdir()
    dest_dir.mkdir()
    src.write_text("original precious content")

    def fake_rename(s: str, d: str) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(_os, "rename", fake_rename)

    opts = CopyOptions(verify=True, verify_algorithm="sha256")
    worker = CopyMoveWorker([str(src)], str(dest_dir), move=True, options=opts)

    # Simulate a corrupted write: checksum verification of the copied data fails.
    monkeypatch.setattr(worker, "_verify_pairs", lambda pairs: (False, "Verify failed: important.txt"))

    with qtbot.waitSignal(worker.finished, timeout=10000) as blocker:
        worker.start()
    worker.wait()

    # Verification must fail AND source file must NOT be unlinked!
    assert blocker.args[0] is False
    assert src.exists(), "Source file was deleted despite verification failure!"
    assert src.read_text() == "original precious content"
    assert not (dest_dir / "important.txt").exists(), "unverified copy left at destination"
    assert list(dest_dir.iterdir()) == []


def test_verified_copy_skips_unoverwritten_and_verifies_renamed(qtbot, tmp_path) -> None:
    src = tmp_path / "src" / "a.txt"
    dest_dir = tmp_path / "dest"
    src.parent.mkdir()
    dest_dir.mkdir()
    src.write_text("NEW_CONTENT")
    # Existing file at dest with different content
    (dest_dir / "a.txt").write_text("OLD_CONTENT")

    # 1. SKIP mode with verify=True must succeed (not compare src against untouched dest)
    opts_skip = CopyOptions(conflict_file=ConflictMode.SKIP, verify=True, verify_algorithm="sha256")
    w_skip = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts_skip)
    with qtbot.waitSignal(w_skip.finished, timeout=5000) as b1:
        w_skip.start()
    w_skip.wait()
    assert b1.args[0] is True, f"Verified SKIP copy failed: {b1.args}"
    assert (dest_dir / "a.txt").read_text() == "OLD_CONTENT"

    # 2. RENAME_COPIED mode with verify=True must verify the renamed copy, not untouched a.txt
    opts_ren = CopyOptions(conflict_file=ConflictMode.RENAME_COPIED, verify=True, verify_algorithm="sha256")
    w_ren = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts_ren)
    with qtbot.waitSignal(w_ren.finished, timeout=5000) as b2:
        w_ren.start()
    w_ren.wait()
    assert b2.args[0] is True, f"Verified RENAME_COPIED copy failed: {b2.args}"
    assert (dest_dir / "a.txt").read_text() == "OLD_CONTENT"
    assert (dest_dir / "a (1).txt").read_text() == "NEW_CONTENT"


