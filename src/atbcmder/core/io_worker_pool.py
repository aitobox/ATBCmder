"""
Global I/O Worker Pool.

Provides a ProcessPoolExecutor wrapper singleton for offloading blocking I/O calls
(such as `os.path.isdir`, file stats, network/archive operations) from the main GUI thread.
"""
from __future__ import annotations

import concurrent.futures
import os
from typing import Any, Callable


def do_isdir(path: str) -> bool:
    """Check if path is a directory."""
    return os.path.isdir(path)


class IoWorkerPool:
    """Singleton process pool executor for I/O operations."""
    _instance: IoWorkerPool | None = None

    def __new__(cls, max_workers: int = 4) -> IoWorkerPool:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, max_workers: int = 4) -> None:
        if not hasattr(self, "_initialized"):
            self._executor: concurrent.futures.ProcessPoolExecutor | None = None
            self._max_workers = max_workers
            self._initialized = True

    def start(self) -> None:
        """Initialize and start the ProcessPoolExecutor if not already running."""
        if self._executor is None:
            self._executor = concurrent.futures.ProcessPoolExecutor(max_workers=self._max_workers)

    def stop(self) -> None:
        """Shutdown the ProcessPoolExecutor gracefully."""
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> concurrent.futures.Future[Any]:
        """Submit a function for execution in the process pool."""
        if self._executor is None:
            self.start()
        assert self._executor is not None
        return self._executor.submit(fn, *args, **kwargs)


def get_io_pool() -> IoWorkerPool:
    """Return the singleton instance of IoWorkerPool."""
    return IoWorkerPool()
