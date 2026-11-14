"""Issue #204: the thumbnail disk cache is bounded by age and size (LRU), pruned off the GUI thread."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from PySide6.QtGui import QColor, QImage

from atbcmder.core import thumbnail_manager as tm
from atbcmder.core.thumbnail_manager import ThumbnailManager, ThumbnailRequest, prune_disk_cache


def _entry(cache: Path, name: str, size: int, age: float, now: float) -> Path:
    path = cache / f"{name}.png"
    path.write_bytes(b"x" * size)
    os.utime(path, (now - age, now - age))
    return path


def test_prune_removes_entries_older_than_age_cap(tmp_path: Path) -> None:
    now = time.time()
    old = _entry(tmp_path, "old", 10, age=100, now=now)
    fresh = _entry(tmp_path, "fresh", 10, age=1, now=now)
    removed = prune_disk_cache(tmp_path, max_bytes=10_000, max_age_seconds=50, now=now)
    assert removed == 1
    assert not old.exists()
    assert fresh.exists()


def test_prune_evicts_least_recently_used_until_under_size_cap(tmp_path: Path) -> None:
    now = time.time()
    a = _entry(tmp_path, "a", 100, age=30, now=now)
    b = _entry(tmp_path, "b", 100, age=20, now=now)
    c = _entry(tmp_path, "c", 100, age=10, now=now)
    removed = prune_disk_cache(tmp_path, max_bytes=150, max_age_seconds=10_000, now=now)
    assert removed == 2
    assert not a.exists() and not b.exists()
    assert c.exists()


def test_prune_ignores_non_png_and_missing_dir(tmp_path: Path) -> None:
    keep = tmp_path / "notes.txt"
    keep.write_bytes(b"x" * 1000)
    assert prune_disk_cache(tmp_path, max_bytes=0, max_age_seconds=0) == 0
    assert keep.exists()
    assert prune_disk_cache(tmp_path / "missing", max_bytes=0, max_age_seconds=0) == 0


def test_prune_within_limits_keeps_everything(tmp_path: Path) -> None:
    now = time.time()
    paths = [_entry(tmp_path, f"f{i}", 10, age=i, now=now) for i in range(5)]
    assert prune_disk_cache(tmp_path, max_bytes=1000, max_age_seconds=1000, now=now) == 0
    assert all(p.exists() for p in paths)


def test_manager_prunes_on_pool_thread_not_caller(tmp_path: Path, monkeypatch, qapp) -> None:
    seen: list[bool] = []
    done = threading.Event()

    def fake_prune(cache_dir, max_bytes, max_age_seconds, now=None):  # noqa: ANN001
        seen.append(threading.current_thread() is threading.main_thread())
        done.set()
        return 0

    monkeypatch.setattr(tm, "prune_disk_cache", fake_prune)
    mgr = ThumbnailManager(cache_dir=str(tmp_path))
    assert done.wait(5.0)
    assert seen == [False]
    mgr.shutdown()


def test_prune_rescheduled_after_many_writes(tmp_path: Path, monkeypatch, qapp) -> None:
    mgr = ThumbnailManager(cache_dir=str(tmp_path))
    calls: list[int] = []
    monkeypatch.setattr(mgr, "schedule_disk_prune", lambda: calls.append(1))
    for _ in range(tm.PRUNE_EVERY_WRITES - 1):
        mgr._note_disk_write()
    assert calls == []
    mgr._note_disk_write()
    assert calls == [1]
    mgr.shutdown()


def test_disk_cache_hit_refreshes_last_use(tmp_path: Path, qapp) -> None:
    src = tmp_path / "img.png"
    img = QImage(8, 8, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    assert img.save(str(src))
    cache = tmp_path / "cache"
    mgr = ThumbnailManager(cache_dir=str(cache))
    mgr._thread_pool.waitForDone(2000)
    assert mgr.get_thumbnail(str(src), 16) is not None
    key = ThumbnailRequest(filepath=str(src), size=16, mtime=os.path.getmtime(src)).cache_key()
    cached = cache / f"{key}.png"
    assert cached.exists()
    stale = time.time() - 10_000
    os.utime(cached, (stale, stale))
    mgr.clear_memory_cache()
    assert mgr.get_thumbnail(str(src), 16) is not None
    assert cached.stat().st_mtime > stale + 5_000
    mgr.shutdown()

