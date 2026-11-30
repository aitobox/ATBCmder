"""
Hash speed benchmark (DC ``cm_Benchmark``, ``fbenchmark.pas``).

Each checksum algorithm ATBCmder offers hashes the same block of random data until
:data:`DATA_SIZE` bytes are done; the results are sorted fastest first. Nothing touches the
disk, so the numbers show CPU speed only.
"""

from __future__ import annotations

import hashlib
import os
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

DATA_SIZE = 256 * 1024 * 1024
BLOCK_SIZE = 1024 * 1024
ALGORITHMS: tuple[str, ...] = ("CRC32", "MD5", "SHA1", "SHA256", "SHA512")


@dataclass(frozen=True)
class HashResult:
    name: str
    time_ms: float
    speed_mbps: float


class _Crc32:
    def __init__(self) -> None:
        self.value = 0

    def update(self, data: bytes) -> None:
        self.value = zlib.crc32(data, self.value)


class _Hasher(Protocol):
    def update(self, data: bytes, /) -> None: ...


def _hasher(name: str) -> _Hasher:
    return _Crc32() if name == "CRC32" else hashlib.new(name.lower())


def run_benchmark(
    *,
    data_size: int = DATA_SIZE,
    block_size: int = BLOCK_SIZE,
    algorithms: tuple[str, ...] = ALGORITHMS,
    on_progress: Callable[[str, int], None] | None = None,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> list[HashResult]:
    """Time every algorithm; returns the results fastest first, or ``[]`` when cancelled.

    *on_progress* receives the algorithm name and the overall percentage.
    """
    block = os.urandom(block_size)
    blocks = max(1, data_size // block_size)
    total = blocks * len(algorithms)
    done = 0
    results: list[HashResult] = []
    for name in algorithms:
        hasher = _hasher(name)
        start = time.perf_counter()
        for _ in range(blocks):
            if is_cancelled():
                return []
            hasher.update(block)
            done += 1
            if on_progress is not None and done % 8 == 0:
                on_progress(name, done * 100 // total)
        elapsed = max(time.perf_counter() - start, 1e-9)
        size_mb = blocks * block_size / (1024 * 1024)
        results.append(HashResult(name, elapsed * 1000, size_mb / elapsed))
    if on_progress is not None:
        on_progress("", 100)
    return sorted(results, key=lambda r: r.time_ms)
