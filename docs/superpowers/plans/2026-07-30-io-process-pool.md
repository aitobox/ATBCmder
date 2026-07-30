# IO Process Pool Isolation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a dedicated Process Pool for IO operations to prevent slow network/disk access from freezing the GUI.

**Architecture:** We will create a global `io_worker_pool.py` that manages a `multiprocessing.Pool` or `ProcessPoolExecutor`. We will refactor `fs_model.py`'s `navigate_to` to dispatch its `os.path.isdir` check to this pool via a QThread bridge, preventing the main thread from blocking.

**Tech Stack:** Python 3.12, PySide6 (Qt6), multiprocessing, concurrent.futures

## Global Constraints
- Target Branch: `dev`
- Python Version: 3.12+ (Type hints required)
- GUI Framework: PySide6
- No bare `except:` clauses.
- Follow existing codebase structure (e.g. `src/atbcmder/core/`).

---

### Task 1: Create Global I/O Worker Pool

**Files:**
- Create: `/Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/io_worker_pool.py`
- Modify: `/Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/main.py`
- Create: `/Users/brainzhang/work/aitobox/ATBCmder/tests/test_io_worker_pool.py`

**Interfaces:**
- Produces: `IoWorkerPool` class with `start()`, `stop()`, and `submit(func, *args)` (returning a Future or invoking a callback).
- Produces: `do_isdir(path: str) -> bool` top-level function for process pool to execute.

- [ ] **Step 1: Write the failing test**

```python
# /Users/brainzhang/work/aitobox/ATBCmder/tests/test_io_worker_pool.py
import pytest
from atbcmder.core.io_worker_pool import IoWorkerPool, do_isdir
import tempfile
import time

def test_io_worker_pool_isdir():
    pool = IoWorkerPool(max_workers=2)
    pool.start()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        future = pool.submit(do_isdir, tmpdir)
        assert future.result(timeout=2.0) is True
        
        future = pool.submit(do_isdir, "/path/that/does/not/exist/12345")
        assert future.result(timeout=2.0) is False

    pool.stop()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_io_worker_pool.py -v`
Expected: FAIL with "ModuleNotFoundError" or "ImportError"

- [ ] **Step 3: Write minimal implementation**

```python
# /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/io_worker_pool.py
import os
import concurrent.futures
from typing import Callable, Any

def do_isdir(path: str) -> bool:
    """Check if path is a directory."""
    return os.path.isdir(path)

class IoWorkerPool:
    _instance = None
    
    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, max_workers: int = 4):
        if not hasattr(self, "_initialized"):
            self._executor = None
            self._max_workers = max_workers
            self._initialized = True

    def start(self):
        if self._executor is None:
            self._executor = concurrent.futures.ProcessPoolExecutor(max_workers=self._max_workers)

    def stop(self):
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None

    def submit(self, fn: Callable, *args: Any, **kwargs: Any) -> concurrent.futures.Future:
        if self._executor is None:
            self.start()
        return self._executor.submit(fn, *args, **kwargs)

# Global accessor
def get_io_pool() -> IoWorkerPool:
    return IoWorkerPool()
```

- [ ] **Step 4: Update main.py to initialize and shutdown the pool**

```python
# Edit /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/main.py
# Add to imports:
# from atbcmder.core.io_worker_pool import get_io_pool

# In main() before QApp exec_:
# get_io_pool().start()

# In main() after QApp exec_:
# get_io_pool().stop()
```

- [ ] **Step 5: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_io_worker_pool.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add tests/test_io_worker_pool.py src/atbcmder/core/io_worker_pool.py src/atbcmder/main.py
git commit -m "feat: Add IoWorkerPool to isolate blocking IO"
```

---

### Task 2: Refactor fs_model.py navigate_to using IO Pool

**Files:**
- Modify: `/Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/fs_model.py`
- Modify: `/Users/brainzhang/work/aitobox/ATBCmder/tests/test_fs_model.py`

**Interfaces:**
- Consumes: `IoWorkerPool.submit()`, `do_isdir`
- Produces: `navigate_to` will no longer block on `os.path.isdir()`. We will create a `QThread` or `QRunnable` bridge inside `fs_model.py` that waits on the Future and then triggers `_finish_navigate_to()`.

- [ ] **Step 1: Write the QThread bridge in fs_model.py**

```python
# Add to /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/fs_model.py
# (Imports: from concurrent.futures import Future; from atbcmder.core.io_worker_pool import get_io_pool, do_isdir)

class IsDirChecker(QThread):
    finished_check = Signal(bool, str, bool) # is_dir, path, push_history

    def __init__(self, future, path, push_history, parent=None):
        super().__init__(parent)
        self.future = future
        self.path = path
        self.push_history = push_history
        self._cancelled = False

    def cancel(self):
        self._cancelled = True
        self.future.cancel()

    def run(self):
        try:
            is_dir = self.future.result(timeout=10.0)
            if not self._cancelled:
                self.finished_check.emit(is_dir, self.path, self.push_history)
        except Exception:
            if not self._cancelled:
                self.finished_check.emit(False, self.path, self.push_history)
```

- [ ] **Step 2: Modify navigate_to to use the bridge**

```python
# In FsModel class in /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/fs_model.py
# Add self._dir_checker = None in __init__

    def navigate_to(self, path: str, push_history: bool = True) -> None:
        """Change the directory asynchronously."""
        if self.is_semantic_results:
            self.exit_semantic_results()
        is_vfs = path.startswith("vfs://")
        if not is_vfs:
            path = os.path.normpath(expand_path(path))

        if self._path == path:
            return

        # Cancel any ongoing check
        if hasattr(self, '_dir_checker') and self._dir_checker and self._dir_checker.isRunning():
            self._dir_checker.cancel()
            self._dir_checker.deleteLater()
            self._dir_checker = None

        if is_vfs:
            self._finish_navigate_to(path, push_history)
        else:
            # Async check
            future = get_io_pool().submit(do_isdir, path)
            self._dir_checker = IsDirChecker(future, path, push_history, self)
            self._dir_checker.finished_check.connect(self._on_isdir_checked)
            self._dir_checker.start()

    def _on_isdir_checked(self, is_dir: bool, path: str, push_history: bool):
        if not is_dir:
            self.load_error.emit(f"Not a directory: {path}")
            return
        self._finish_navigate_to(path, push_history)

    def _finish_navigate_to(self, path: str, push_history: bool) -> None:
        # Move the rest of the old navigate_to logic here:
        if self._flat_view:
            self._flat_view = False
            self.flat_view_changed.emit(False)
        if push_history:
            self._nav_history.push(
                path,
                self._selected_entry_names(),
                self._active_entry_name(),
            )
        else:
            self._nav_history.set_current(path)
        self._path = path
        self._selected.clear()
        self._is_navigation = True
        self._load_directory()
        self.apply_auto_refresh_config()
```

- [ ] **Step 3: Run existing tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -v`
Expected: Some tests might fail because `navigate_to` is now async. You may need to add `qtbot.waitUntil` in tests or use `qtbot.waitSignal(fs_model.loaded)`.

- [ ] **Step 4: Fix tests if needed**

If tests fail, modify `tests/test_fs_model.py` to correctly wait for signals since navigation is no longer completely synchronous.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_fs_model.py
git commit -m "refactor: Make fs_model navigate_to non-blocking via IoWorkerPool"
```
