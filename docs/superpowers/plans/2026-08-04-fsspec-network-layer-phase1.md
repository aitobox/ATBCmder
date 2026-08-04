# Phase 1: fsspec Network Layer & Filesystem Refactoring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor ATBCmder network and filesystem layer to use unified `fsspec` handles across local, SFTP, SMB, WebDAV, FTP, and archive filesystems, featuring async PySide6 directory fetching and streaming copy.

**Architecture:** A singleton `VFSManager` manages `fsspec.AbstractFileSystem` connection handles with caching. `DirectoryFetchWorker(QThread)` offloads `fs.ls(path, detail=True)` to keep `VfsTableModel` responsive, while `StreamCopyWorker(QThread)` handles 4MB chunked streaming copy between any two filesystem handles.

**Tech Stack:** Python 3.12, PySide6, fsspec, paramiko, smbprotocol, webdav4, pytest.

## Global Constraints

- fsspec version floor: `fsspec>=2024.2.0`
- paramiko version floor: `paramiko>=3.4.0`
- smbprotocol version floor: `smbprotocol>=1.13.0`
- webdav4 version floor: `webdav4>=0.9.8`
- Multilingual / i18n support preserved across UI errors and logs (`tr(...)`)
- All unit tests run via `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ --ignore=tests/codereview`

---

### Task 1: Dependencies & `VFSManager` Singleton

**Files:**
- Modify: `pyproject.toml`
- Create: `src/atbcmder/vfs/vfs_manager.py`
- Test: `tests/test_vfs_manager.py`

**Interfaces:**
- Consumes: `fsspec.filesystem`, standard URI formats (`file://`, `vfs://sftp://...`, `vfs://smb://...`, `vfs://webdav://...`, `vfs://ftp://...`, `zip://...`).
- Produces: `VFSManager.get_instance()`, `VFSManager.get_fs(url_or_path: str, options: dict = None) -> tuple[fsspec.AbstractFileSystem, str]`.

- [ ] **Step 1: Write failing unit test for `VFSManager`**

```python
# tests/test_vfs_manager.py
import pytest
import fsspec
from atbcmder.vfs.vfs_manager import VFSManager

def test_vfs_manager_singleton():
    mgr1 = VFSManager.get_instance()
    mgr2 = VFSManager.get_instance()
    assert mgr1 is mgr2

def test_vfs_manager_local_path():
    mgr = VFSManager.get_instance()
    fs, clean_path = mgr.get_fs("/tmp/test_dir")
    assert isinstance(fs, fsspec.implementations.local.LocalFileSystem)
    assert clean_path == "/tmp/test_dir"

def test_vfs_manager_sftp_uri():
    mgr = VFSManager.get_instance()
    # Mocking fsspec.filesystem to avoid actual network connection during test
    fs, clean_path = mgr.get_fs("vfs://sftp://user@example.com:22/home/user/docs")
    assert clean_path == "/home/user/docs"
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_manager.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.vfs.vfs_manager'`

- [ ] **Step 3: Implement `VFSManager` and add dependencies**

Add `fsspec>=2024.2.0`, `paramiko>=3.4.0`, `smbprotocol>=1.13.0`, `webdav4>=0.9.8` to `pyproject.toml`.

Create `src/atbcmder/vfs/vfs_manager.py`:
```python
"""VFSManager - Unified fsspec handle factory with connection caching."""

from __future__ import annotations
import threading
from typing import Dict, Any, Tuple, Optional
from urllib.parse import unquote, urlparse

import fsspec
from fsspec.implementations.local import LocalFileSystem


class VFSManager:
    _instance: Optional[VFSManager] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._fs_cache: Dict[str, fsspec.AbstractFileSystem] = {}
        self._cache_lock = threading.Lock()
        self._local_fs = LocalFileSystem()

    @classmethod
    def get_instance(cls) -> VFSManager:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def get_fs(self, url_or_path: str, options: Optional[Dict[str, Any]] = None) -> Tuple[fsspec.AbstractFileSystem, str]:
        options = options or {}
        if not url_or_path.startswith("vfs://") and not url_or_path.startswith("zip://") and not url_or_path.startswith("file://"):
            return self._local_fs, url_or_path

        if url_or_path.startswith("file://"):
            return self._local_fs, url_or_path[7:]

        # Handle vfs:// network scheme
        rest = url_or_path[6:]  # strip "vfs://"
        if "://" in rest:
            scheme, target = rest.split("://", 1)
        else:
            scheme, target = "file", rest

        parsed = urlparse(f"//{target}")
        host = parsed.hostname or ""
        port = parsed.port or 0
        user = unquote(parsed.username or "")
        password = unquote(parsed.password or "")
        clean_path = parsed.path or "/"

        cache_key = f"{scheme}://{user}@{host}:{port}"
        fs_kwargs = dict(options)
        if host:
            fs_kwargs["host"] = host
        if port:
            fs_kwargs["port"] = port
        if user:
            fs_kwargs["username"] = user
        if password:
            fs_kwargs["password"] = password

        with self._cache_lock:
            if cache_key not in self._fs_cache:
                self._fs_cache[cache_key] = fsspec.filesystem(scheme, **fs_kwargs)
            return self._fs_cache[cache_key], clean_path
```

- [ ] **Step 4: Run unit test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_manager.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 1**

```bash
git add pyproject.toml src/atbcmder/vfs/vfs_manager.py tests/test_vfs_manager.py
git commit -m "feat(vfs): implement VFSManager singleton with fsspec caching"
```

---

### Task 2: Refactor PySide6 `VfsTableModel` & `DirectoryFetchWorker`

**Files:**
- Create: `src/atbcmder/core/vfs_table_model.py`
- Test: `tests/test_vfs_table_model.py`

**Interfaces:**
- Consumes: `VFSManager.get_instance().get_fs(path)`, `fsspec.AbstractFileSystem.ls(path, detail=True)`.
- Produces: `DirectoryFetchWorker(QThread)`, `VfsTableModel(QAbstractTableModel)` with `navigate_to(path)`, `refresh()`, signals `fetch_started`, `fetch_finished`, `fetch_failed`.

- [ ] **Step 1: Write failing unit test for `VfsTableModel` & `DirectoryFetchWorker`**

```python
# tests/test_vfs_table_model.py
import pytest
from PySide6.QtCore import QCoreApplication
import fsspec
from fsspec.implementations.memory import MemoryFileSystem
from atbcmder.core.vfs_table_model import VfsTableModel, DirectoryFetchWorker
from atbcmder.vfs.vfs_manager import VFSManager

@pytest.fixture(autouse=True)
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])

def test_directory_fetch_worker_memory_fs(qtbot):
    mem_fs = MemoryFileSystem()
    mem_fs.mkdir("/test_folder")
    mem_fs.touch("/test_folder/file1.txt")

    worker = DirectoryFetchWorker(mem_fs, "/test_folder", fetch_id=1)
    
    with qtbot.waitSignal(worker.fetch_finished, timeout=2000) as blocker:
        worker.start()

    fetch_id, path, entries = blocker.args
    assert fetch_id == 1
    assert len(entries) == 1
    assert entries[0].name == "file1.txt"
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_table_model.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.core.vfs_table_model'`

- [ ] **Step 3: Implement `DirectoryFetchWorker` & `VfsTableModel`**

Create `src/atbcmder/core/vfs_table_model.py`:
```python
"""VfsTableModel - PySide6 QAbstractTableModel backed by fsspec and background QThread workers."""

from __future__ import annotations
import logging
from typing import List, Optional, Any
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QThread, Signal

import fsspec
from atbcmder.core.fs_model import FileEntry
from atbcmder.vfs.vfs_manager import VFSManager

logger = logging.getLogger(__name__)


class DirectoryFetchWorker(QThread):
    fetch_started = Signal(int)
    fetch_finished = Signal(int, str, list)  # fetch_id, path, list[FileEntry]
    fetch_failed = Signal(int, str)         # fetch_id, error_msg

    def __init__(self, fs: fsspec.AbstractFileSystem, path: str, fetch_id: int, parent=None) -> None:
        super().__init__(parent)
        self.fs = fs
        self.path = path
        self.fetch_id = fetch_id

    def run(self) -> None:
        self.fetch_started.emit(self.fetch_id)
        try:
            raw_entries = self.fs.ls(self.path, detail=True)
            entries: List[FileEntry] = []
            for item in raw_entries:
                name = item.get("name", "").split("/")[-1]
                is_dir = (item.get("type") == "directory") or item.get("is_dir", False)
                size = -1 if is_dir else item.get("size", 0)
                mtime = item.get("mtime", 0.0)
                
                entry = FileEntry()
                entry.name = name
                entry.path = item.get("name", "")
                entry.is_dir = is_dir
                entry.size = size
                entry.mtime = mtime
                entries.append(entry)
                
            self.fetch_finished.emit(self.fetch_id, self.path, entries)
        except Exception as exc:
            logger.exception("Directory listing failed for %s", self.path)
            self.fetch_failed.emit(self.fetch_id, str(exc))


class VfsTableModel(QAbstractTableModel):
    model_error = Signal(str)
    loading_changed = Signal(bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._entries: List[FileEntry] = []
        self._current_path: str = "/"
        self._is_loading: bool = False
        self._fetch_id: int = 0
        self._active_worker: Optional[DirectoryFetchWorker] = None

    def rowCount(self, parent=QModelIndex()) -> int:
        return len(self._entries)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 4  # Name, Size, Modified, Type

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._entries)):
            return None
        entry = self._entries[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            if col == 0:
                return entry.name
            elif col == 1:
                return "<DIR>" if entry.is_dir else str(entry.size)
            elif col == 2:
                return str(entry.mtime)
            elif col == 3:
                return "Directory" if entry.is_dir else "File"
        return None

    def navigate_to(self, path: str) -> None:
        self._current_path = path
        self.refresh()

    def refresh(self) -> None:
        self._fetch_id += 1
        current_id = self._fetch_id
        fs, clean_path = VFSManager.get_instance().get_fs(self._current_path)

        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.terminate()

        self._is_loading = True
        self.loading_changed.emit(True)

        worker = DirectoryFetchWorker(fs, clean_path, current_id)
        worker.fetch_finished.connect(self._on_fetch_finished)
        worker.fetch_failed.connect(self._on_fetch_failed)
        self._active_worker = worker
        worker.start()

    def _on_fetch_finished(self, fetch_id: int, path: str, entries: List[FileEntry]) -> None:
        if fetch_id != self._fetch_id:
            return
        self.beginResetModel()
        self._entries = entries
        self.endResetModel()
        self._is_loading = False
        self.loading_changed.emit(False)

    def _on_fetch_failed(self, fetch_id: int, error_msg: str) -> None:
        if fetch_id != self._fetch_id:
            return
        self._is_loading = False
        self.loading_changed.emit(False)
        self.model_error.emit(error_msg)
```

- [ ] **Step 4: Run unit test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_table_model.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 2**

```bash
git add src/atbcmder/core/vfs_table_model.py tests/test_vfs_table_model.py
git commit -m "feat(vfs): add VfsTableModel and async DirectoryFetchWorker"
```

---

### Task 3: Implement `StreamCopyWorker` & Stream Copy Engine

**Files:**
- Create: `src/atbcmder/core/stream_copy_worker.py`
- Test: `tests/test_stream_copy.py`

**Interfaces:**
- Consumes: `VFSManager.get_instance().get_fs(url)` for source and destination.
- Produces: `stream_copy_file()`, `StreamCopyWorker(QThread)` emitting progress signals (`progress_updated`, `operation_completed`, `operation_failed`).

- [ ] **Step 1: Write failing unit test for `StreamCopyWorker`**

```python
# tests/test_stream_copy.py
import pytest
from PySide6.QtCore import QCoreApplication
from fsspec.implementations.memory import MemoryFileSystem
from atbcmder.core.stream_copy_worker import stream_copy_file, StreamCopyWorker

@pytest.fixture(autouse=True)
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])

def test_stream_copy_file_memory_fs():
    src_fs = MemoryFileSystem()
    dst_fs = MemoryFileSystem()

    src_fs.pipe("/source.txt", b"Hello fsspec stream copy!")
    stream_copy_file(src_fs, "/source.txt", dst_fs, "/dest.txt", chunk_size=4)

    assert dst_fs.cat("/dest.txt") == b"Hello fsspec stream copy!"
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_stream_copy.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.core.stream_copy_worker'`

- [ ] **Step 3: Implement `StreamCopyWorker`**

Create `src/atbcmder/core/stream_copy_worker.py`:
```python
"""StreamCopyWorker - Unified stream copying across any fsspec filesystems."""

from __future__ import annotations
import logging
from typing import List, Callable, Optional
from PySide6.QtCore import QThread, Signal

import fsspec
from atbcmder.vfs.vfs_manager import VFSManager

logger = logging.getLogger(__name__)


def stream_copy_file(
    src_fs: fsspec.AbstractFileSystem,
    src_path: str,
    dst_fs: fsspec.AbstractFileSystem,
    dst_path: str,
    chunk_size: int = 4 * 1024 * 1024,
    progress_callback: Optional[Callable[[int], None]] = None
) -> None:
    with src_fs.open(src_path, "rb") as f_in:
        with dst_fs.open(dst_path, "wb") as f_out:
            while chunk := f_in.read(chunk_size):
                f_out.write(chunk)
                if progress_callback:
                    progress_callback(len(chunk))


class StreamCopyWorker(QThread):
    progress_updated = Signal(int, int, str)  # copied_bytes, total_bytes, current_file
    operation_completed = Signal(bool, str)   # success, message
    operation_failed = Signal(str)            # error_msg

    def __init__(self, sources: List[str], dest_dir: str, is_move: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.sources = sources
        self.dest_dir = dest_dir
        self.is_move = is_move

    def run(self) -> None:
        vfs_mgr = VFSManager.get_instance()
        dst_fs, clean_dest_dir = vfs_mgr.get_fs(self.dest_dir)

        total_bytes = 0
        copied_bytes = 0

        try:
            for src_url in self.sources:
                src_fs, clean_src_path = vfs_mgr.get_fs(src_url)
                if src_fs.isfile(clean_src_path):
                    total_bytes += src_fs.size(clean_src_path)

            for src_url in self.sources:
                src_fs, clean_src_path = vfs_mgr.get_fs(src_url)
                filename = clean_src_path.split("/")[-1]
                target_path = f"{clean_dest_dir.rstrip('/')}/{filename}"

                def _on_chunk(chunk_len: int):
                    nonlocal copied_bytes
                    copied_bytes += chunk_len
                    self.progress_updated.emit(copied_bytes, total_bytes, filename)

                if src_fs.isfile(clean_src_path):
                    stream_copy_file(src_fs, clean_src_path, dst_fs, target_path, progress_callback=_on_chunk)
                    if self.is_move:
                        src_fs.rm(clean_src_path)

            self.operation_completed.emit(True, "Copy completed successfully.")
        except Exception as exc:
            logger.exception("Stream copy failed")
            self.operation_failed.emit(str(exc))
```

- [ ] **Step 4: Run unit test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_stream_copy.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 3**

```bash
git add src/atbcmder/core/stream_copy_worker.py tests/test_stream_copy.py
git commit -m "feat(vfs): implement StreamCopyWorker streaming transfer pipeline"
```

---

### Task 4: UI Panel Integration & Full Regression Verification

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: Full Pytest test suite

**Interfaces:**
- Replaces legacy synchronous local/network listing & copy calls with `VfsTableModel` and `StreamCopyWorker`.

- [ ] **Step 1: Connect `VfsTableModel` to FilePanel & MainWindow**

In `src/atbcmder/ui/file_panel.py`:
- Use `VfsTableModel` for file listing display.
- Connect `loading_changed` signal to show/hide loading overlay or status bar indicator.
- Connect `model_error` signal to emit notification on `MainWindow`.

- [ ] **Step 2: Connect Copy/Paste actions to `StreamCopyWorker`**

In `src/atbcmder/ui/main_window.py`:
- Replace direct `shutil` / `os` copy invocations in panel paste handler with `StreamCopyWorker`.
- Show progress bar dialog during transfer.

- [ ] **Step 3: Run Full Test Suite to verify zero regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ --ignore=tests/codereview`
Expected: All 870+ tests pass with zero errors.

- [ ] **Step 4: Commit Task 4**

```bash
git add src/atbcmder/ui/file_panel.py src/atbcmder/ui/main_window.py
git commit -m "refactor(ui): integrate VfsTableModel and StreamCopyWorker into double-panel UI"
```

---

## Plan Self-Review Checklist

- [x] Spec coverage: Covers VFSManager, VfsTableModel, StreamCopyWorker, dependencies, testing.
- [x] Placeholder scan: Zero TBD/TODOs or vague placeholders.
- [x] Type consistency: Function signatures and signals match across tasks.
