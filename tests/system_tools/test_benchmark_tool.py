"""
Tests for the disk benchmark tool.
"""

import os
import tempfile

import pytest

from atbcmder.tool.benchmark_tool import BenchmarkWorker, BenchmarkResult


class TestBenchmarkWorker:
    def test_sequential_write(self, tmp_path):
        worker = BenchmarkWorker()
        path = str(tmp_path / "bench_write.tmp")
        result = worker.run_sequential_write(path, size_mb=1.0, buffer_kb=64)
        assert result.test_type == "seq_write"
        assert result.throughput_mbps > 0
        assert result.duration_seconds > 0
        assert len(result.errors) == 0

    def test_sequential_read(self, tmp_path):
        # Create a file first
        worker = BenchmarkWorker()
        path = str(tmp_path / "bench_read.tmp")
        # Create 1MB file
        with open(path, "wb") as f:
            f.write(os.urandom(1024 * 1024))

        result = worker.run_sequential_read(path, buffer_kb=64)
        assert result.test_type == "seq_read"
        assert result.throughput_mbps > 0
        assert len(result.errors) == 0

        os.unlink(path)

    def test_cancel(self):
        worker = BenchmarkWorker()
        worker.cancel()
        assert worker._cancelled is True

    def test_random_io(self, tmp_path):
        worker = BenchmarkWorker()
        path = str(tmp_path / "bench_random.tmp")
        # Create a file for random I/O
        with open(path, "wb") as f:
            f.write(os.urandom(1024 * 100))

        result = worker.run_random_io(path, io_size_kb=4, num_ops=10, write=False)
        assert result.test_type == "random_read"
        assert result.iops > 0
        assert result.avg_latency_ms > 0

        os.unlink(path)

    def test_run_all(self, tmp_path):
        worker = BenchmarkWorker()
        results = worker.run_all(str(tmp_path), size_mb=0.5, buffer_kb=64)
        assert len(results) >= 3  # write, read, random
        for r in results:
            assert isinstance(r, BenchmarkResult)