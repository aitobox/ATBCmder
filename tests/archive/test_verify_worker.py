"""
Tests for VerifyWorker — post-copy checksum verification.
"""
from __future__ import annotations

import os

import pytest

from atbcmder.core.verify_worker import VerifyWorker


class TestVerifyWorker:
    def test_identical_files_pass(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src.txt"
        dest = tmp_path / "dest.txt"
        src.write_text("hello world")
        dest.write_text("hello world")
        w = VerifyWorker([(str(src), str(dest))], "sha256")
        with qtbot.waitSignal(w.finished_verify, timeout=5000) as blocker:
            w.start()
        assert blocker.args[0] is True
        w.wait()

    def test_different_files_fail(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src.txt"
        dest = tmp_path / "dest.txt"
        src.write_text("hello world")
        dest.write_text("hello earth")
        w = VerifyWorker([(str(src), str(dest))], "sha256")
        with qtbot.waitSignal(w.finished_verify, timeout=5000) as blocker:
            w.start()
        assert blocker.args[0] is False
        w.wait()

    def test_md5_algorithm(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src.txt"
        dest = tmp_path / "dest.txt"
        src.write_text("test content")
        dest.write_text("test content")
        w = VerifyWorker([(str(src), str(dest))], "md5")
        with qtbot.waitSignal(w.finished_verify, timeout=5000) as blocker:
            w.start()
        assert blocker.args[0] is True
        w.wait()

    def test_crc32_algorithm(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src.txt"
        dest = tmp_path / "dest.txt"
        src.write_text("test content")
        dest.write_text("test content")
        w = VerifyWorker([(str(src), str(dest))], "crc32")
        with qtbot.waitSignal(w.finished_verify, timeout=5000) as blocker:
            w.start()
        assert blocker.args[0] is True
        w.wait()

    def test_multiple_pairs(self, qtbot, tmp_path) -> None:
        pairs = []
        for i in range(3):
            src = tmp_path / f"src_{i}.txt"
            dest = tmp_path / f"dest_{i}.txt"
            src.write_text(f"content {i}")
            dest.write_text(f"content {i}")
            pairs.append((str(src), str(dest)))
        w = VerifyWorker(pairs, "sha256")
        with qtbot.waitSignal(w.finished_verify, timeout=5000) as blocker:
            w.start()
        assert blocker.args[0] is True
        assert "3" in blocker.args[1]
        w.wait()

    def test_empty_files_pass(self, qtbot, tmp_path) -> None:
        src = tmp_path / "src.txt"
        dest = tmp_path / "dest.txt"
        src.write_text("")
        dest.write_text("")
        w = VerifyWorker([(str(src), str(dest))], "sha256")
        with qtbot.waitSignal(w.finished_verify, timeout=5000) as blocker:
            w.start()
        assert blocker.args[0] is True
        w.wait()

    def test_large_file(self, qtbot, tmp_path) -> None:
        src = tmp_path / "large_src.bin"
        dest = tmp_path / "large_dest.bin"
        data = os.urandom(100000)  # 100KB
        src.write_bytes(data)
        dest.write_bytes(data)
        w = VerifyWorker([(str(src), str(dest))], "sha256")
        with qtbot.waitSignal(w.finished_verify, timeout=10000) as blocker:
            w.start()
        assert blocker.args[0] is True
        w.wait()

    def test_skips_directories(self, qtbot, tmp_path) -> None:
        d = tmp_path / "subdir"
        d.mkdir()
        src = tmp_path / "src.txt"
        dest = tmp_path / "dest.txt"
        src.write_text("content")
        dest.write_text("content")
        w = VerifyWorker([(str(d), str(d)), (str(src), str(dest))], "sha256")
        with qtbot.waitSignal(w.finished_verify, timeout=5000) as blocker:
            w.start()
        assert blocker.args[0] is True
        w.wait()
