"""Hot-path CPU fixes in BinaryDiffer, SyncCompareWorker, DeepScanWorker and operation_log (#391)."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from atbcmder.core.config import Config


# --- BinaryDiffer -------------------------------------------------------------

@pytest.mark.parametrize("pos", [0, 65535, 65536, 200_000, 299_999])
def test_find_first_diff_offsets(tmp_path, pos):
    from atbcmder.core.differ import BinaryDiffer

    data = bytearray(os.urandom(300_000))
    left = tmp_path / "l.bin"
    right = tmp_path / "r.bin"
    left.write_bytes(bytes(data))
    data[pos] ^= 0xFF
    right.write_bytes(bytes(data))
    assert BinaryDiffer()._find_first_diff(str(left), str(right)) == pos


def test_find_first_diff_identical_and_length_mismatch(tmp_path):
    from atbcmder.core.differ import BinaryDiffer

    a = tmp_path / "a"
    b = tmp_path / "b"
    a.write_bytes(b"x" * 70_000)
    b.write_bytes(b"x" * 70_000)
    assert BinaryDiffer()._find_first_diff(str(a), str(b)) == -1
    b.write_bytes(b"x" * 70_010)
    assert BinaryDiffer()._find_first_diff(str(a), str(b)) == 70_000


# --- SyncCompareWorker --------------------------------------------------------

def _compare(left, right, **kw):
    from atbcmder.core.sync_dirs_workers import SyncCompareWorker

    captured = []
    kw.setdefault("recursive", False)
    kw.setdefault("by_content", False)
    kw.setdefault("ignore_date", False)
    worker = SyncCompareWorker(left_dir=str(left), right_dir=str(right), **kw)
    worker.finished_compare.connect(captured.append)
    worker.run()
    return worker, captured[0]


def test_by_content_skips_reading_files_of_different_size(tmp_path):
    from atbcmder.core.sync_dirs_workers import SyncCompareWorker

    left = tmp_path / "L"
    right = tmp_path / "R"
    left.mkdir()
    right.mkdir()
    (left / "f.txt").write_text("short")
    (right / "f.txt").write_text("much longer content")
    with patch.object(SyncCompareWorker, "_files_equal_by_content",
                      side_effect=AssertionError("must not read")):
        _, results = _compare(left, right, by_content=True)
    assert [r.rel_path for r in results] == ["f.txt"]


def test_file_filter_parsed_once(tmp_path):
    left = tmp_path / "L"
    right = tmp_path / "R"
    left.mkdir()
    right.mkdir()
    for name in ("a.txt", "b.log", "c.txt", "skip.txt"):
        (left / name).write_text(name)
    worker, results = _compare(left, right, file_filter="*.txt|skip*")
    assert sorted(r.rel_path for r in results) == ["a.txt", "c.txt"]
    assert worker._parsed_filter == ("*.txt|skip*", ["*.txt"], ["skip*"])


def test_progress_signals_are_throttled(tmp_path, monkeypatch):
    from atbcmder.core import sync_dirs_workers

    left = tmp_path / "L"
    right = tmp_path / "R"
    for root in (left, right):
        for i in range(30):
            (root / f"d{i}").mkdir(parents=True)
    monkeypatch.setattr(sync_dirs_workers, "_PROGRESS_INTERVAL_SECS", 3600)
    worker = sync_dirs_workers.SyncCompareWorker(
        left_dir=str(left), right_dir=str(right), recursive=True, by_content=False, ignore_date=False
    )
    messages: list[str] = []
    worker.progress.connect(messages.append)
    worker.run()
    assert len(messages) <= 2


def test_content_compare_always_emits_final_bytes(tmp_path, monkeypatch):
    from atbcmder.core import sync_dirs_workers

    monkeypatch.setattr(sync_dirs_workers, "_PROGRESS_INTERVAL_SECS", 3600)
    a = tmp_path / "a"
    b = tmp_path / "b"
    payload = os.urandom(3 * 1024 * 1024 + 5)
    a.write_bytes(payload)
    b.write_bytes(payload)
    worker = sync_dirs_workers.SyncCompareWorker(
        left_dir=str(tmp_path), right_dir=str(tmp_path), recursive=False, by_content=True, ignore_date=False
    )
    emitted: list[tuple] = []
    worker.progress_bytes.connect(lambda p, done, total: emitted.append((done, total)))
    assert worker._files_equal_by_content(str(a), str(b))
    assert emitted[0] == (0, len(payload))
    assert emitted[-1] == (len(payload), len(payload))
    assert len(emitted) < 5


# --- DeepScanWorker -----------------------------------------------------------

def test_deep_scan_skips_stat_without_attribute_filters(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker

    (tmp_path / "Report.TXT").write_text("x")
    (tmp_path / "other.bin").write_text("x")
    found: list[str] = []
    worker = DeepScanWorker(str(tmp_path), pattern="report")
    worker.file_found.connect(found.append)
    statted: list[str] = []
    real_stat = os.stat

    def spy(path, *args, **kwargs):
        statted.append(os.fspath(path))
        return real_stat(path, *args, **kwargs)

    with patch("atbcmder.core.search_backends.os.stat", spy):
        worker.run()
    assert found == [str(tmp_path / "Report.TXT")]
    assert str(tmp_path / "Report.TXT") not in statted


def test_deep_scan_still_applies_size_filter(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker

    (tmp_path / "small.txt").write_text("x")
    (tmp_path / "big.txt").write_text("x" * 100)
    found: list[str] = []
    worker = DeepScanWorker(str(tmp_path), pattern="*.txt", min_size=10)
    worker.file_found.connect(found.append)
    worker.run()
    assert found == [str(tmp_path / "big.txt")]


def test_deep_scan_content_match_non_ascii(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker

    (tmp_path / "zh.txt").write_text("前言 needle 结尾", encoding="utf-8")
    (tmp_path / "none.txt").write_text("nothing here", encoding="utf-8")
    found: list[str] = []
    worker = DeepScanWorker(str(tmp_path), pattern="*", content_text="NEEDLE")
    worker.file_found.connect(found.append)
    worker.run()
    assert found == [str(tmp_path / "zh.txt")]


# --- operation_log ------------------------------------------------------------

@pytest.fixture
def _log_cfg(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module
    from atbcmder.core import operation_log

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    monkeypatch.setattr(operation_log, "_last_backup_prune", None)
    Config._instance = None
    cfg = Config()
    cfg.set("log", "enabled", True)
    cfg.set("log", "filename", str(tmp_path / "ops.log"))
    cfg.set("log", "rotation_enabled", True)
    cfg.set("log", "rotation_file_count", 3)
    yield cfg
    Config._instance = None


def test_write_log_prunes_backups_only_when_limit_changes(tmp_path: Path, _log_cfg):
    from atbcmder.core import operation_log

    calls: list[int] = []
    real = operation_log._delete_rotation_backups

    def spy(path, minimum_index=1):
        calls.append(minimum_index)
        real(path, minimum_index)

    with patch.object(operation_log, "_delete_rotation_backups", spy):
        for i in range(5):
            assert operation_log.write_log(f"line {i}")
        assert calls == [3]
        (tmp_path / "ops.log.5").write_text("old")
        _log_cfg.set("log", "rotation_file_count", 2)
        assert operation_log.write_log("after shrink")
    assert calls == [3, 2]
    assert not (tmp_path / "ops.log.5").exists()
