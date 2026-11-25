"""
Global I/O Worker Pool.

Provides a ThreadPoolExecutor wrapper singleton for offloading blocking I/O calls
(such as `os.path.isdir`, file stats, network/archive operations) from the main GUI thread.

Design note: We intentionally use ThreadPoolExecutor (not ProcessPoolExecutor) so that
this pool works correctly inside a Nuitka-frozen macOS .app bundle submitted to the
Mac App Store.  ProcessPoolExecutor uses the `spawn` start-method on macOS, which
causes every worker process to re-execute the application entry point and crash
immediately in the sandbox.  Thread-based I/O offload is sufficient here because
`do_isdir` and similar helpers are pure I/O – they release the GIL while waiting
and therefore scale just as well across threads.
"""
from __future__ import annotations

import concurrent.futures
import os
import threading
from typing import Any, Callable


def do_isdir(path: str) -> bool:
    """Check if path is a directory."""
    return os.path.isdir(path)


class IoWorkerPool:
    """Singleton thread pool executor for I/O operations.

    Uses ThreadPoolExecutor instead of ProcessPoolExecutor so that the pool works
    correctly inside a Nuitka-frozen macOS .app bundle with App Sandbox enabled.
    """
    _instance: IoWorkerPool | None = None
    _instance_lock = threading.Lock()

    def __new__(cls, max_workers: int = 4) -> IoWorkerPool:
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, max_workers: int = 4) -> None:
        with self._instance_lock:
            if not hasattr(self, "_initialized"):
                self._lock = threading.Lock()
                self._executor: concurrent.futures.ThreadPoolExecutor | None = None
                self._max_workers = max_workers
                self._initialized = True

    def start(self) -> None:
        """Initialize and start the ThreadPoolExecutor if not already running."""
        with self._lock:
            if self._executor is None:
                self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=self._max_workers)

    def stop(self) -> None:
        """Shutdown the ThreadPoolExecutor gracefully."""
        with self._lock:
            executor = self._executor
            self._executor = None
        if executor is not None:
            executor.shutdown(wait=True)

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> concurrent.futures.Future[Any]:
        """Submit a function for execution in the thread pool."""
        with self._lock:
            if self._executor is None:
                self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=self._max_workers)
            executor = self._executor
        return executor.submit(fn, *args, **kwargs)


def get_io_pool() -> IoWorkerPool:
    """Return the singleton instance of IoWorkerPool."""
    return IoWorkerPool()
