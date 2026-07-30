"""
Tests for IoWorkerPool process pool.
"""
import tempfile
import pytest

from atbcmder.core.io_worker_pool import IoWorkerPool, do_isdir, get_io_pool


def test_io_worker_pool_isdir():
    pool = IoWorkerPool(max_workers=2)
    pool.start()

    with tempfile.TemporaryDirectory() as tmpdir:
        future = pool.submit(do_isdir, tmpdir)
        assert future.result(timeout=2.0) is True

        future = pool.submit(do_isdir, "/path/that/does/not/exist/12345")
        assert future.result(timeout=2.0) is False

    pool.stop()


def test_get_io_pool_singleton():
    pool1 = get_io_pool()
    pool2 = get_io_pool()
    assert pool1 is pool2
