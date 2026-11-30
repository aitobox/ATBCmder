"""
Disk benchmark tool — sequential and random I/O performance testing.

Run in a QThread to keep the UI responsive.
"""

from __future__ import annotations

import logging
import os
import random
import shutil
import tempfile
import time
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

@dataclass
class BenchmarkResult:
    """Result of a single benchmark test."""
    test_type: str          # "seq_write", "seq_read", "random_read", "random_write"
    throughput_mbps: float   # MB/s (0 for random tests)
    iops: float             # IOPS (0 for sequential tests)
    avg_latency_ms: float   # average latency
    duration_seconds: float
    file_size_mb: float
    buffer_size_kb: int
    errors: list[str] = None


# The four tests run_all() performs, in order.
TEST_TYPES = ("seq_write", "seq_read", "random_read", "random_write")

# Free space a run needs beyond the test file itself.
_FREE_SPACE_MARGIN = 0.1


def _bypass_cache(f: object) -> None:
    """Ask macOS not to cache this file, so reads hit the disk instead of RAM."""
    try:
        import fcntl

        flag = getattr(fcntl, "F_NOCACHE", None)
        if flag is not None:
            fcntl.fcntl(f.fileno(), flag, 1)  # type: ignore[attr-defined]
    except (ImportError, OSError, ValueError) as exc:
        logger.debug("F_NOCACHE not applied: %s", exc)


def check_target(folder: str, size_mb: float) -> Optional[str]:
    """Return why *folder* cannot host a *size_mb* test file ("missing", "read_only",
    "no_space"), or None when it can."""
    if not folder or "://" in folder or not os.path.isdir(folder):
        return "missing"
    if not os.access(folder, os.W_OK | os.X_OK):
        return "read_only"
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        return "missing"
    if free < size_mb * 1024 * 1024 * (1 + _FREE_SPACE_MARGIN):
        return "no_space"
    return None


# ---------------------------------------------------------------------------
# Benchmark worker
# ---------------------------------------------------------------------------

class BenchmarkWorker(QObject):
    """Disk benchmark worker — sequential + random I/O tests."""

    progress = Signal(int)              # 0-100 within the current test
    stage = Signal(str)                 # test type about to run (see TEST_TYPES)
    result_ready = Signal(BenchmarkResult)
    finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    # --- sequential write ---

    def run_sequential_write(self, path: str, size_mb: float, buffer_kb: int = 64) -> BenchmarkResult:
        """Write a file sequentially and measure throughput."""
        buffer = os.urandom(buffer_kb * 1024)
        total_bytes = int(size_mb * 1024 * 1024)
        iterations = total_bytes // len(buffer)
        errors: list[str] = []

        start = time.time()
        completed = 0
        try:
            with open(path, "wb") as f:
                _bypass_cache(f)
                for i in range(iterations):
                    if self._cancelled:
                        break
                    f.write(buffer)
                    completed += 1
                    if i % (iterations // 100 + 1) == 0:
                        self.progress.emit(int(i / iterations * 100))
                f.flush()
                os.fsync(f.fileno())
        except Exception as e:
            errors.append(str(e))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

        elapsed = time.time() - start
        actual_bytes = completed * len(buffer)
        throughput = (actual_bytes / (1024 * 1024)) / elapsed if elapsed > 0 else 0

        result = BenchmarkResult(
            test_type="seq_write",
            throughput_mbps=round(throughput, 2),
            iops=0,
            avg_latency_ms=round((elapsed / completed) * 1000, 3) if completed > 0 else 0,
            duration_seconds=round(elapsed, 3),
            file_size_mb=size_mb,
            buffer_size_kb=buffer_kb,
            errors=errors,
        )
        self.result_ready.emit(result)
        return result

    # --- sequential read ---

    def run_sequential_read(self, path: str, buffer_kb: int = 64) -> BenchmarkResult:
        """Read a file sequentially and measure throughput."""
        buffer = bytearray(buffer_kb * 1024)
        errors: list[str] = []

        try:
            file_size = os.path.getsize(path)
        except Exception:
            file_size = 0

        iterations = file_size // len(buffer) if file_size > 0 else 0

        start = time.time()
        completed = 0
        try:
            with open(path, "rb") as f:
                _bypass_cache(f)
                for i in range(iterations):
                    if self._cancelled:
                        break
                    f.readinto(buffer)
                    completed += 1
                    if i % (iterations // 100 + 1) == 0:
                        self.progress.emit(int(i / iterations * 100))
        except Exception as e:
            errors.append(str(e))
            file_size = 0

        elapsed = time.time() - start
        actual_bytes = completed * len(buffer)
        throughput = (actual_bytes / (1024 * 1024)) / elapsed if elapsed > 0 else 0

        result = BenchmarkResult(
            test_type="seq_read",
            throughput_mbps=round(throughput, 2),
            iops=0,
            avg_latency_ms=round((elapsed / completed) * 1000, 3) if completed > 0 else 0,
            duration_seconds=round(elapsed, 3),
            file_size_mb=round(file_size / (1024 * 1024), 2),
            buffer_size_kb=buffer_kb,
            errors=errors,
        )
        self.result_ready.emit(result)
        return result

    # --- random I/O ---

    def run_random_io(self, path: str, io_size_kb: int = 4, num_ops: int = 1000, write: bool = False) -> BenchmarkResult:
        """Random 4KB (or io_size) read/write test."""
        io_size = io_size_kb * 1024
        buffer = os.urandom(io_size)
        errors: list[str] = []

        try:
            file_size = os.path.getsize(path)
        except Exception:
            file_size = 0

        # Generate random offsets
        max_offset = max(0, file_size - io_size)
        offsets = [random.randint(0, max_offset) for _ in range(num_ops)]

        start = time.time()
        completed = 0
        try:
            with open(path, "r+b") as f:
                _bypass_cache(f)
                for i in range(num_ops):
                    if self._cancelled:
                        break
                    f.seek(offsets[i])
                    if write:
                        f.write(buffer)
                    else:
                        f.read(io_size)
                    completed += 1
                    if i % (num_ops // 100 + 1) == 0:
                        self.progress.emit(int(i / num_ops * 100))
                if write:
                    f.flush()
                    os.fsync(f.fileno())
        except Exception as e:
            errors.append(str(e))

        elapsed = time.time() - start
        iops = completed / elapsed if elapsed > 0 else 0
        avg_latency = (elapsed / completed) * 1000 if completed > 0 else 0

        result = BenchmarkResult(
            test_type="random_write" if write else "random_read",
            throughput_mbps=0,
            iops=round(iops, 1),
            avg_latency_ms=round(avg_latency, 3),
            duration_seconds=round(elapsed, 3),
            file_size_mb=round(file_size / (1024 * 1024), 2),
            buffer_size_kb=io_size_kb,
            errors=errors,
        )
        self.result_ready.emit(result)
        return result

    def run_all(self, path: str, size_mb: float = 100, buffer_kb: int = 64) -> list[BenchmarkResult]:
        """Run all benchmarks sequentially."""
        results: list[BenchmarkResult] = []
        with tempfile.NamedTemporaryFile(
            dir=path, prefix=".atb_bench_", suffix=".tmp", delete=False
        ) as tf:
            test_path = tf.name

        try:
            # Write test (also removes test_path when finished)
            self.stage.emit("seq_write")
            results.append(self.run_sequential_write(test_path, size_mb, buffer_kb))

            if self._cancelled:
                self.finished.emit()
                return results

            # Read test
            self.stage.emit("seq_read")
            self._create_test_file(test_path, size_mb, buffer_kb)
            if self._cancelled:
                self.finished.emit()
                return results
            results.append(self.run_sequential_read(test_path, buffer_kb))

            if self._cancelled:
                self.finished.emit()
                return results

            # Random read
            self.stage.emit("random_read")
            results.append(self.run_random_io(test_path, io_size_kb=4, num_ops=500, write=False))

            if self._cancelled:
                self.finished.emit()
                return results

            # Random write
            self.stage.emit("random_write")
            results.append(self.run_random_io(test_path, io_size_kb=4, num_ops=500, write=True))
        finally:
            try:
                os.unlink(test_path)
            except OSError:
                pass

        self.finished.emit()
        return results

    def _create_test_file(self, path: str, size_mb: float, buffer_kb: int) -> None:
        """Create a test file for read benchmarks."""
        buffer = os.urandom(buffer_kb * 1024)
        total_bytes = int(size_mb * 1024 * 1024)
        iterations = total_bytes // len(buffer)
        try:
            with open(path, "wb") as f:
                _bypass_cache(f)  # keep the file out of RAM so the read test measures the disk
                for _ in range(iterations):
                    if self._cancelled:
                        break
                    f.write(buffer)
                f.flush()
                os.fsync(f.fileno())
        except Exception as exc:
            logger.warning("Failed to create benchmark test file %s: %s", path, exc)