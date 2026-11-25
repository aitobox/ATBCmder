"""Tests for directory conflict resolution (conflict_dir option) — Bug 2."""
from __future__ import annotations

import os


def test_dir_conflict_merge(tmp_path, qtbot):
    """conflict_dir=MERGE: directories are merged silently."""
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions, ConflictMode

    src = tmp_path / "src_dir"
    src.mkdir()
    (src / "a.txt").write_text("hello")

    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "src_dir").mkdir()  # Collision

    opts = CopyOptions()
    opts.conflict_dir = ConflictMode.MERGE
    worker = CopyMoveWorker([str(src)], str(dest), move=False, options=opts)

    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
    worker.wait()

    assert (dest / "src_dir" / "a.txt").exists()


def test_dir_conflict_skip(tmp_path, qtbot):
    """conflict_dir=SKIP: entire directory tree is skipped."""
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions, ConflictMode

    src = tmp_path / "mydir"
    src.mkdir()
    (src / "file.txt").write_text("should not appear")

    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "mydir").mkdir()  # Collision

    opts = CopyOptions()
    opts.conflict_dir = ConflictMode.SKIP
    worker = CopyMoveWorker([str(src)], str(dest), move=False, options=opts)

    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
    worker.wait()

    assert not (dest / "mydir" / "file.txt").exists()


def test_dir_conflict_ask_merge(tmp_path, qtbot):
    """conflict_dir=ASK + resolve merge: dir_conflict_detected emitted, file copied."""
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions, ConflictMode

    src = tmp_path / "shared"
    src.mkdir()
    (src / "new.txt").write_text("new")

    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "shared").mkdir()  # Collision

    opts = CopyOptions()
    opts.conflict_dir = ConflictMode.ASK
    worker = CopyMoveWorker([str(src)], str(dest), move=False, options=opts)

    seen = []
    def on_dir_conflict(s, d):
        seen.append((s, d))
        worker.resolve_dir_conflict("merge")

    worker.dir_conflict_detected.connect(on_dir_conflict)

    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
    worker.wait()

    assert len(seen) == 1
    assert (dest / "shared" / "new.txt").exists()


def test_dir_conflict_ask_skip(tmp_path, qtbot):
    """conflict_dir=ASK + resolve skip: directory tree is not copied."""
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions, ConflictMode

    src = tmp_path / "shared"
    src.mkdir()
    (src / "new.txt").write_text("new")

    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "shared").mkdir()  # Collision

    opts = CopyOptions()
    opts.conflict_dir = ConflictMode.ASK
    worker = CopyMoveWorker([str(src)], str(dest), move=False, options=opts)

    def on_dir_conflict(s, d):
        worker.resolve_dir_conflict("skip")

    worker.dir_conflict_detected.connect(on_dir_conflict)

    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
    worker.wait()

    assert not (dest / "shared" / "new.txt").exists()


def test_dir_conflict_ask_cancel(tmp_path, qtbot):
    """conflict_dir=ASK + cancel: worker reports failure."""
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions, ConflictMode

    src = tmp_path / "shared"
    src.mkdir()
    (src / "new.txt").write_text("new")

    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "shared").mkdir()  # Collision

    opts = CopyOptions()
    opts.conflict_dir = ConflictMode.ASK
    worker = CopyMoveWorker([str(src)], str(dest), move=False, options=opts)

    results = []
    def on_done(ok, msg):
        results.append(ok)

    worker.finished.connect(on_done)

    def on_dir_conflict(s, d):
        worker.resolve_dir_conflict("cancel")

    worker.dir_conflict_detected.connect(on_dir_conflict)

    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
    worker.wait()

    assert results == [False]


def test_dir_conflict_ask_skip_all(tmp_path, qtbot):
    """skip_all suppresses subsequent dir conflicts."""
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions, ConflictMode

    dest = tmp_path / "dest"
    dest.mkdir()

    sources = []
    for name in ("alpha", "beta"):
        s = tmp_path / name
        s.mkdir()
        (s / "x.txt").write_text("x")
        (dest / name).mkdir()  # Collision
        sources.append(str(s))

    opts = CopyOptions()
    opts.conflict_dir = ConflictMode.ASK
    worker = CopyMoveWorker(sources, str(dest), move=False, options=opts)

    call_count = [0]
    def on_dir_conflict(s, d):
        call_count[0] += 1
        worker.resolve_dir_conflict("skip_all")

    worker.dir_conflict_detected.connect(on_dir_conflict)

    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
    worker.wait()

    assert call_count[0] == 1
    assert not (dest / "alpha" / "x.txt").exists()
    assert not (dest / "beta" / "x.txt").exists()
