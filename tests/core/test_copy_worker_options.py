"""
Tests for CopyMoveWorker with advanced CopyOptions (conflict modes, filters,
verify, exclude empty dirs, follow links, check free space).
"""
from __future__ import annotations

import os
import time

import pytest

from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.copy_options import CopyOptions, ConflictMode


class TestConflictFileOverwriteOlder:
    def test_overwrite_older_skips_older_src(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        dest = dest_dir / "file.txt"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("old source")
        dest.write_text("newer dest")
        os.utime(str(dest), (time.time() + 10, time.time() + 10))
        os.utime(str(src), (time.time(), time.time()))

        opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE_OLDER)
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert dest.read_text() == "newer dest"

    def test_overwrite_older_overwrites_newer_src(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        dest = dest_dir / "file.txt"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("newer source")
        dest.write_text("old dest")
        os.utime(str(src), (time.time() + 10, time.time() + 10))
        os.utime(str(dest), (time.time(), time.time()))

        opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE_OLDER)
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert dest.read_text() == "newer source"


class TestConflictAutoRename:
    def test_auto_rename_target(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        dest = dest_dir / "file.txt"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("source content")
        dest.write_text("existing content")

        opts = CopyOptions(conflict_file=ConflictMode.AUTO_RENAME_TARGET)
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert (dest_dir / "file (1).txt").read_text() == "existing content"
        assert dest.read_text() == "source content"


class TestConflictRenameCopied:
    def test_rename_copied(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        dest = dest_dir / "file.txt"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("source content")
        dest.write_text("existing content")

        opts = CopyOptions(conflict_file=ConflictMode.RENAME_COPIED)
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert dest.read_text() == "existing content"
        assert (dest_dir / "file (1).txt").read_text() == "source content"


class TestConflictSkip:
    def test_skip_mode(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        dest = dest_dir / "file.txt"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("source content")
        dest.write_text("existing content")

        opts = CopyOptions(conflict_file=ConflictMode.SKIP)
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert dest.read_text() == "existing content"


class TestExcludeEmptyDirs:
    def test_exclude_empty_dirs(self, qtbot, tmp_path) -> None:
        src_dir = tmp_path / "src"
        dest_dir = tmp_path / "dest"
        src_dir.mkdir()
        dest_dir.mkdir()
        (src_dir / "emptydir").mkdir()
        (src_dir / "nonempty").mkdir()
        (src_dir / "nonempty" / "file.txt").write_text("content")

        opts = CopyOptions(exclude_empty_dirs=True)
        worker = CopyMoveWorker([str(src_dir)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert (dest_dir / "src" / "nonempty").is_dir()
        assert (dest_dir / "src" / "nonempty" / "file.txt").exists()
        assert not (dest_dir / "src" / "emptydir").exists()


class TestVerify:
    def test_verify_success(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("hello world")

        opts = CopyOptions(verify=True, verify_algorithm="sha256")
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=10000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert (dest_dir / "file.txt").read_text() == "hello world"


class TestCheckFreeSpace:
    def test_check_free_space_passes(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src" / "bigfile"
        dest_dir = tmp_path / "dest"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("x" * 100)

        opts = CopyOptions(check_free_space=True)
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=opts)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert (dest_dir / "bigfile").exists()


class TestBackwardCompatibility:
    def test_legacy_overwrite_true(self, qtbot, tmp_path) -> None:
        """Legacy overwrite=True without options should auto-overwrite."""
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        dest = dest_dir / "file.txt"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("new content")
        dest.write_text("old content")

        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, overwrite=True)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert dest.read_text() == "new content"

    def test_legacy_overwrite_false_asks(self, qtbot, tmp_path) -> None:
        """Legacy overwrite=False without options should use ASK mode."""
        src = tmp_path / "src" / "file.txt"
        dest_dir = tmp_path / "dest"
        dest = dest_dir / "file.txt"
        src.parent.mkdir()
        dest_dir.mkdir()
        src.write_text("new content")
        dest.write_text("old content")

        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, overwrite=False)
        worker.conflict_detected.connect(lambda s, d: worker.resolve_conflict("overwrite"))
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        assert blocker.args[0] is True
        worker.wait()
        assert dest.read_text() == "new content"
