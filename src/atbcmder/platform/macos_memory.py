"""
macOS Memory Compaction and Pressure Relief Utilities.

Provides interface to Python garbage collection and macOS libsystem_malloc's
`malloc_zone_pressure_relief` system call to release free heap pages back to the kernel.
"""
from __future__ import annotations

import ctypes
import gc
import logging
import sys
from dataclasses import dataclass
from time import perf_counter

logger = logging.getLogger(__name__)

_pressure_relief_fn = None

if sys.platform == "darwin":
    try:
        _libc = ctypes.CDLL(None)
        if not hasattr(_libc, "malloc_zone_pressure_relief"):
            _libc = ctypes.CDLL("/usr/lib/libc.dylib")
        if hasattr(_libc, "malloc_zone_pressure_relief"):
            _pressure_relief_fn = _libc.malloc_zone_pressure_relief
            _pressure_relief_fn.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            _pressure_relief_fn.restype = ctypes.c_size_t
    except Exception as e:
        logger.debug("malloc_zone_pressure_relief unavailable: %s", e)


@dataclass(frozen=True, slots=True)
class MemoryCompactionReport:
    """Independent stage results, not a measurement of process memory saved."""

    gc_collected: int | None
    gc_elapsed_ms: float
    allocator_available: bool
    allocator_freed_bytes: int | None
    allocator_elapsed_ms: float
    gc_failed: bool = False
    allocator_failed: bool = False


def release_allocator_memory() -> int | None:
    """Ask libsystem_malloc to unmap free heap pages without running Python gc.

    Takes <1 ms on macOS and returns the kernel-reported freed byte count, or
    ``None`` when the allocator relief API is unavailable or fails.
    """
    relief = _pressure_relief_fn
    if relief is None:
        return None
    try:
        return max(0, int(relief(None, 0)))
    except Exception:
        logger.debug("Allocator memory relief failed")
        return None


def compact_memory_detailed() -> MemoryCompactionReport:
    """Collect unreachable objects, then request relief of already-free pages.

    Run at a GUI-safe point when Qt wrappers may be finalized. Failures are
    represented by flags, never retained exceptions or tracebacks. An unavailable
    or unattempted allocator has no byte result; a successful zero is distinct.
    """
    relief = _pressure_relief_fn
    started = perf_counter()
    try:
        collected = gc.collect()
    except Exception:
        logger.debug("Explicit memory collection failed")
        return MemoryCompactionReport(
            None, (perf_counter() - started) * 1000,
            relief is not None, None, 0.0, gc_failed=True,
        )
    gc_elapsed_ms = (perf_counter() - started) * 1000
    if relief is None:
        return MemoryCompactionReport(collected, gc_elapsed_ms, False, None, 0.0)

    started = perf_counter()
    freed = None
    failed = False
    try:
        freed = max(0, int(relief(None, 0)))
    except Exception:
        failed = True
        logger.debug("Allocator memory relief failed")
    return MemoryCompactionReport(
        collected, gc_elapsed_ms, True, freed,
        (perf_counter() - started) * 1000, allocator_failed=failed,
    )


def compact_memory() -> int:
    """Compatibility entry point: allocator bytes, or zero if unavailable/failed."""
    return compact_memory_detailed().allocator_freed_bytes or 0


def get_current_rss_bytes() -> int | None:
    """Return current RSS bytes, or None when sampling is unavailable."""
    try:
        import os

        import psutil

        return int(psutil.Process(os.getpid()).memory_info().rss)
    except Exception:
        return None


def get_current_rss_mb() -> float:
    """Compatibility entry point: RSS in MiB, or zero if sampling fails."""
    rss = get_current_rss_bytes()
    return rss / 1024 / 1024 if rss is not None else 0.0
