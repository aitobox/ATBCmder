"""
macOS Memory Compaction and Pressure Relief Utilities.

Provides interface to Python garbage collection and macOS libsystem_malloc's
`malloc_zone_pressure_relief` system call to release free heap pages back to the kernel.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import gc
import logging
import sys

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


def compact_memory() -> int:
    """Run Python GC and release free heap pages back to the macOS kernel.

    Returns:
        int: Bytes freed by the system allocator on macOS, or 0 if unsupported/on other platforms.
    """
    gc.collect()
    if _pressure_relief_fn is not None:
        try:
            freed = _pressure_relief_fn(None, 0)
            return int(freed)
        except Exception as e:
            logger.debug("Failed executing malloc_zone_pressure_relief: %s", e)
    return 0


def get_current_rss_mb() -> float:
    """Return the current resident set size (RSS) in megabytes."""
    try:
        import os
        import psutil
        return float(psutil.Process(os.getpid()).memory_info().rss / 1024 / 1024)
    except Exception:
        return 0.0
