"""GC objects, allocator bytes and unavailable telemetry stay distinct."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict
from types import SimpleNamespace
from typing import Any

import psutil
import pytest

from atbcmder.platform import macos_memory as memory


def detailed() -> Any:
    """Fail clearly on the missing product interface before implementation."""
    assert hasattr(memory, "compact_memory_detailed")
    return memory.compact_memory_detailed()


def test_gc_and_allocator_have_separate_results(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    stamps = iter([1.0, 1.003, 2.0, 2.005])
    monkeypatch.setattr(memory.gc, "collect", lambda: calls.append("gc") or 7)

    def relief(zone: None, goal: int) -> int:
        assert zone is None and goal == 0
        calls.append("allocator")
        return 2**40

    monkeypatch.setattr(memory, "_pressure_relief_fn", relief)
    monkeypatch.setattr(memory, "perf_counter", lambda: next(stamps), raising=False)
    report = detailed()
    assert calls == ["gc", "allocator"]
    assert report.gc_collected == 7
    assert report.gc_elapsed_ms == pytest.approx(3.0)
    assert report.allocator_available is True
    assert report.allocator_freed_bytes == 2**40
    assert report.allocator_elapsed_ms == pytest.approx(5.0)
    assert not report.gc_failed and not report.allocator_failed
    with pytest.raises(FrozenInstanceError):
        report.gc_collected = 0


def test_unsupported_allocator_is_not_successful_zero_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(memory.gc, "collect", lambda: 0)
    monkeypatch.setattr(memory, "_pressure_relief_fn", None)
    unavailable = detailed()
    assert unavailable.gc_collected == 0
    assert unavailable.allocator_available is False
    assert unavailable.allocator_freed_bytes is None
    assert unavailable.allocator_elapsed_ms == 0.0
    assert not unavailable.allocator_failed
    monkeypatch.setattr(memory, "_pressure_relief_fn", lambda zone, goal: 0)
    available = detailed()
    assert available.allocator_available is True
    assert available.allocator_freed_bytes == 0


def test_allocator_failure_does_not_retain_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(memory.gc, "collect", lambda: 3)

    def fail(zone: None, goal: int) -> int:
        raise OSError("synthetic allocator failure")

    monkeypatch.setattr(memory, "_pressure_relief_fn", fail)
    report = detailed()
    assert report.gc_collected == 3
    assert report.allocator_available and report.allocator_failed
    assert report.allocator_freed_bytes is None
    assert all(not isinstance(value, BaseException) for value in asdict(report).values())
    assert memory.compact_memory() == 0


def test_gc_failure_skips_allocator(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> int:
        raise RuntimeError("synthetic GC failure")

    def unexpected_relief(zone: None, goal: int) -> int:
        pytest.fail("allocator must not run after GC failed")

    monkeypatch.setattr(memory.gc, "collect", fail)
    monkeypatch.setattr(memory, "_pressure_relief_fn", unexpected_relief)
    report = detailed()
    assert report.gc_failed
    assert report.gc_collected is None
    assert report.allocator_available
    assert report.allocator_freed_bytes is None
    assert not report.allocator_failed
    assert memory.compact_memory() == 0


@pytest.mark.parametrize("freed", [0, 4096, 2**40])
def test_compatibility_entrypoint_returns_allocator_bytes(
    monkeypatch: pytest.MonkeyPatch, freed: int,
) -> None:
    monkeypatch.setattr(memory.gc, "collect", lambda: 9)
    monkeypatch.setattr(memory, "_pressure_relief_fn", lambda zone, goal: freed)
    assert memory.compact_memory() == freed


def test_rss_bytes_and_mb_share_the_same_units(monkeypatch: pytest.MonkeyPatch) -> None:
    assert hasattr(memory, "get_current_rss_bytes")
    monkeypatch.setattr(
        psutil, "Process",
        lambda pid: SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=1572864)),
    )
    assert memory.get_current_rss_bytes() == 1572864
    assert memory.get_current_rss_mb() == 1.5


def test_rss_failure_is_unavailable_not_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    assert hasattr(memory, "get_current_rss_bytes")

    def unavailable(pid: int) -> None:
        raise psutil.AccessDenied(pid)

    monkeypatch.setattr(psutil, "Process", unavailable)
    assert memory.get_current_rss_bytes() is None
    assert memory.get_current_rss_mb() == 0.0
