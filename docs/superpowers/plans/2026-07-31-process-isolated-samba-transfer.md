# Process-Isolated Out-of-Process File Transfer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a Process-Isolated File Transfer Engine (`ProcessTransferWorker`) that moves heavy copy/move operations and Samba/network transfers to a separate Python process with 10Hz rate-limited IPC, adaptive buffer sizes, active yield sleep throttling, and destination watcher muting to guarantee zero GUI freezes under poor network or high disk load conditions.

**Architecture:** A `TransferDispatcher` decides whether to launch `CopyMoveWorker` (in-process QThread) or `ProcessTransferWorker` (out-of-process `subprocess`). The worker runs `atbcmder.worker.process_main` over line-delimited JSON IPC (`stdin`/`stdout`). `FileSystemModel` exposes `mute_watcher_path()` / `unmute_watcher_path()` to avoid GUI main thread filesystem stat loops during network copies.

**Tech Stack:** Python 3.12, PySide6 (Qt6), `subprocess`, `json`, `pytest`, `QTimer`.

## Global Constraints
- Target python version: Python 3.12+ (type hints required everywhere).
- Test runner: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
- Standard style: Fusion style, cross-platform POSIX/macOS compatibility.
- Zero GUI thread blocking: No `os.stat` or synchronous socket read/write on main GUI thread for network paths.

---

### Task 1: IPC Protocol Specification & Data Models (`ipc_protocol.py`)

**Files:**
- Create: `src/atbcmder/worker/__init__.py`
- Create: `src/atbcmder/worker/ipc_protocol.py`
- Test: `tests/test_ipc_protocol.py`

**Interfaces:**
- Produces: `IPCMessage`, `serialize_ipc_message(msg_type, payload)`, `deserialize_ipc_message(raw_line)`

- [ ] **Step 1: Write failing test for IPC serialization**

```python
# tests/test_ipc_protocol.py
from atbcmder.worker.ipc_protocol import serialize_ipc_message, deserialize_ipc_message, IPCMessageType

def test_ipc_message_serialization():
    payload = {"cmd": "start", "sources": ["/tmp/a.txt"], "dest": "/tmp/b.txt"}
    line = serialize_ipc_message(IPCMessageType.COMMAND, payload)
    assert line.endswith("\n")
    
    msg_type, data = deserialize_ipc_message(line)
    assert msg_type == IPCMessageType.COMMAND
    assert data["cmd"] == "start"
    assert data["sources"] == ["/tmp/a.txt"]
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_ipc_protocol.py`
Expected: FAIL with ModuleNotFoundError or ImportError

- [ ] **Step 3: Implement IPC protocol module**

```python
# src/atbcmder/worker/__init__.py
"""Worker package for isolated process operations."""
```

```python
# src/atbcmder/worker/ipc_protocol.py
"""IPC protocol definition for subprocess worker communication."""
from __future__ import annotations

import json
from enum import Enum
from typing import Any, Tuple

class IPCMessageType(str, Enum):
    COMMAND = "command"
    EVENT = "event"
    LOG = "log"

def serialize_ipc_message(msg_type: IPCMessageType | str, payload: dict[str, Any]) -> str:
    type_str = msg_type.value if isinstance(msg_type, IPCMessageType) else str(msg_type)
    doc = {"type": type_str, "payload": payload}
    return json.dumps(doc, ensure_ascii=False) + "\n"

def deserialize_ipc_message(raw_line: str) -> Tuple[IPCMessageType, dict[str, Any]]:
    raw_line = raw_line.strip()
    if not raw_line:
        raise ValueError("Empty IPC message line")
    doc = json.loads(raw_line)
    msg_type = IPCMessageType(doc.get("type", "event"))
    payload = doc.get("payload", {})
    return msg_type, payload
```

- [ ] **Step 4: Run test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_ipc_protocol.py`
Expected: PASS

- [ ] **Step 5: Commit Task 1**

```bash
git add src/atbcmder/worker/ tests/test_ipc_protocol.py
git commit -m "feat(worker): implement IPC protocol serialization for subprocess worker"
```

---

### Task 2: Subprocess Worker IO Engine (`io_engine.py`)

**Files:**
- Create: `src/atbcmder/worker/io_engine.py`
- Test: `tests/test_io_engine.py`

**Interfaces:**
- Consumes: `CopyOptions`
- Produces: `ProcessIOEngine.copy_file()`, adaptive buffer logic, yielding delay

- [ ] **Step 1: Write failing test for ProcessIOEngine**

```python
# tests/test_io_engine.py
import os
import tempfile
from atbcmder.worker.io_engine import ProcessIOEngine
from atbcmder.core.copy_options import CopyOptions

def test_io_engine_file_copy(tmp_path):
    src = tmp_path / "source.bin"
    dest = tmp_path / "dest.bin"
    src.write_bytes(b"A" * 100000)

    progress_reports = []
    def on_progress(file_path, bytes_done, total_bytes):
        progress_reports.append((bytes_done, total_bytes))

    engine = ProcessIOEngine(on_progress=on_progress, low_impact=True)
    success, msg = engine.copy_file(str(src), str(dest), CopyOptions())

    assert success is True
    assert dest.read_bytes() == b"A" * 100000
    assert len(progress_reports) > 0
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_io_engine.py`
Expected: FAIL with ModuleNotFoundError

- [ ] **Step 3: Implement ProcessIOEngine**

```python
# src/atbcmder/worker/io_engine.py
"""Subprocess IO Engine with adaptive buffers and yielding delays."""
from __future__ import annotations

import os
import shutil
import time
from typing import Callable, Optional
from atbcmder.core.copy_options import CopyOptions

class ProcessIOEngine:
    def __init__(
        self,
        on_progress: Optional[Callable[[str, int, int], None]] = None,
        low_impact: bool = False,
        is_remote: bool = False,
    ) -> None:
        self.on_progress = on_progress
        self.low_impact = low_impact
        self.is_remote = is_remote
        self.cancelled = False
        self.paused = False

        # Adaptive buffer size selection
        if is_remote:
            self.buffer_size = 65536  # 64KB for remote/network shares
        else:
            self.buffer_size = 262144  # 256KB for local disk

        # Yield delay selection
        if low_impact:
            self.yield_delay = 0.015  # 15ms sleep between chunks
        else:
            self.yield_delay = 0.001  # 1ms active GIL yield

    def copy_file(self, src: str, dest: str, options: CopyOptions) -> tuple[bool, str]:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            total_size = os.path.getsize(src)
        except OSError as e:
            return False, f"Failed to stat source file: {e}"

        copied_bytes = 0
        try:
            with open(src, "rb") as fsrc, open(dest, "wb") as fdst:
                if options.reserve_space and total_size > 0:
                    try:
                        fdst.truncate(total_size)
                    except OSError:
                        pass

                while not self.cancelled:
                    while self.paused and not self.cancelled:
                        time.sleep(0.1)

                    chunk = fsrc.read(self.buffer_size)
                    if not chunk:
                        break
                    fdst.write(chunk)
                    copied_bytes += len(chunk)

                    if self.on_progress:
                        self.on_progress(src, copied_bytes, total_size)

                    if self.yield_delay > 0:
                        time.sleep(self.yield_delay)

            if self.cancelled:
                try:
                    os.unlink(dest)
                except OSError:
                    pass
                return False, "Cancelled"

            if options.copy_date_time:
                try:
                    shutil.copystat(src, dest)
                except OSError:
                    pass

            return True, "Success"
        except Exception as e:
            return False, str(e)
```

- [ ] **Step 4: Run test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_io_engine.py`
Expected: PASS

- [ ] **Step 5: Commit Task 2**

```bash
git add src/atbcmder/worker/io_engine.py tests/test_io_engine.py
git commit -m "feat(worker): implement ProcessIOEngine with adaptive buffer and yield delay"
```

---

### Task 3: Worker Entry Point (`process_main.py`)

**Files:**
- Create: `src/atbcmder/worker/process_main.py`
- Test: `tests/test_process_main.py`

**Interfaces:**
- CLI entrypoint: `python -m atbcmder.worker.process_main`
- Consumes: stdin IPC commands
- Produces: stdout IPC events

- [ ] **Step 1: Write failing integration test for process_main**

```python
# tests/test_process_main.py
import sys
import subprocess
import json
import time
from atbcmder.worker.ipc_protocol import serialize_ipc_message, IPCMessageType

def test_process_main_execution(tmp_path):
    src = tmp_path / "input.dat"
    dest = tmp_path / "output.dat"
    src.write_bytes(b"HELLO WORKER" * 5000)

    cmd = [sys.executable, "-m", "atbcmder.worker.process_main"]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={"PYTHONPATH": "src"}
    )

    start_cmd = serialize_ipc_message(
        IPCMessageType.COMMAND,
        {"cmd": "start", "sources": [str(src)], "dest": str(dest), "options": {}}
    )
    proc.stdin.write(start_cmd)
    proc.stdin.flush()

    events = []
    for line in proc.stdout:
        events.append(json.loads(line))
        if "finished" in line:
            break

    proc.terminate()
    assert dest.read_bytes() == b"HELLO WORKER" * 5000
    assert any(e["payload"].get("evt") == "finished" for e in events)
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_process_main.py`
Expected: FAIL with ModuleNotFoundError or process failure

- [ ] **Step 3: Implement process_main entry point**

```python
# src/atbcmder/worker/process_main.py
"""Standalone Subprocess Entrypoint for File Transfer Operations."""
from __future__ import annotations

import sys
import json
import os
from atbcmder.worker.ipc_protocol import deserialize_ipc_message, serialize_ipc_message, IPCMessageType
from atbcmder.worker.io_engine import ProcessIOEngine
from atbcmder.core.copy_options import CopyOptions

def send_event(evt_type: str, **kwargs) -> None:
    payload = {"evt": evt_type, **kwargs}
    msg = serialize_ipc_message(IPCMessageType.EVENT, payload)
    sys.stdout.write(msg)
    sys.stdout.flush()

def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            _, payload = deserialize_ipc_message(line)
            cmd = payload.get("cmd")
            if cmd == "start":
                sources = payload.get("sources", [])
                dest = payload.get("dest", "")
                low_impact = payload.get("low_impact", False)
                is_remote = any(s.startswith("vfs://") or "smb" in s for s in sources) or dest.startswith("vfs://") or "smb" in dest

                def on_progress(file_path, done, total):
                    send_event("progress", file=file_path, bytes=done, total_bytes=total)

                engine = ProcessIOEngine(on_progress=on_progress, low_impact=low_impact, is_remote=is_remote)
                options = CopyOptions()

                success_all = True
                for src in sources:
                    dest_file = os.path.join(dest, os.path.basename(src)) if os.path.isdir(dest) else dest
                    ok, msg = engine.copy_file(src, dest_file, options)
                    if not ok:
                        success_all = False
                        send_event("finished", success=False, message=msg)
                        break

                if success_all:
                    send_event("finished", success=True, message="Completed successfully")
            elif cmd == "cancel":
                send_event("finished", success=False, message="Cancelled")
                sys.exit(0)
        except Exception as e:
            send_event("finished", success=False, message=str(e))
            sys.exit(1)

if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_process_main.py`
Expected: PASS

- [ ] **Step 5: Commit Task 3**

```bash
git add src/atbcmder/worker/process_main.py tests/test_process_main.py
git commit -m "feat(worker): implement process_main standalone CLI entrypoint for transfers"
```

---

### Task 4: DirWatcher Muting Support in FileSystemModel (`fs_model.py`)

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:570-650`
- Test: `tests/test_fs_model_mute.py`

**Interfaces:**
- Produces: `FileSystemModel.mute_path(path: str)`, `FileSystemModel.unmute_path(path: str)`, `FileSystemModel.is_path_muted(path: str) -> bool`

- [ ] **Step 1: Write failing test for path muting in FileSystemModel**

```python
# tests/test_fs_model_mute.py
from atbcmder.core.fs_model import FileSystemModel

def test_filesystem_model_path_muting(qtbot):
    model = FileSystemModel()
    model.mute_path("/Volumes/smb_share/testdir")
    assert model.is_path_muted("/Volumes/smb_share/testdir") is True

    model.unmute_path("/Volumes/smb_share/testdir")
    assert model.is_path_muted("/Volumes/smb_share/testdir") is False
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model_mute.py`
Expected: FAIL with AttributeError: 'FileSystemModel' object has no attribute 'mute_path'

- [ ] **Step 3: Implement path muting in FileSystemModel**

In `src/atbcmder/core/fs_model.py`, add `_muted_paths: set[str]` initialization and path muting methods:

```python
# In FileSystemModel.__init__:
self._muted_paths: set[str] = set()

def mute_path(self, path: str) -> None:
    norm = os.path.normpath(path)
    self._muted_paths.add(norm)
    if norm in self._watcher.directories():
        self._watcher.removePath(norm)

def unmute_path(self, path: str) -> None:
    norm = os.path.normpath(path)
    self._muted_paths.discard(norm)
    self._update_watcher_path()

def is_path_muted(self, path: str) -> bool:
    return os.path.normpath(path) in self._muted_paths

def _on_dir_changed(self, path: str) -> None:
    if self.is_path_muted(path):
        return
    # existing _on_dir_changed logic...
```

- [ ] **Step 4: Run test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model_mute.py`
Expected: PASS

- [ ] **Step 5: Commit Task 4**

```bash
git add src/atbcmder/core/fs_model.py tests/test_fs_model_mute.py
git commit -m "feat(core): add dir_watcher path muting support to FileSystemModel"
```

---

### Task 5: Transfer Dispatcher & GUI ProcessWorker Integration (`transfer_dispatcher.py`)

**Files:**
- Create: `src/atbcmder/core/transfer_dispatcher.py`
- Test: `tests/test_transfer_dispatcher.py`

**Interfaces:**
- Consumes: `CopyMoveWorker`, `process_main.py`, `FileSystemModel`
- Produces: `TransferDispatcher.dispatch_copy(...) -> QThread | ProcessTransferWorker`

- [ ] **Step 1: Write failing test for TransferDispatcher**

```python
# tests/test_transfer_dispatcher.py
from atbcmder.core.transfer_dispatcher import TransferDispatcher, should_use_process_worker

def test_transfer_dispatcher_selection():
    # Large file should trigger process worker
    assert should_use_process_worker(
        sources=["/tmp/large.iso"],
        dest_dir="/tmp",
        total_size=200 * 1024 * 1024,
        low_impact=False
    ) is True

    # Small local file should use in-process worker
    assert should_use_process_worker(
        sources=["/tmp/small.txt"],
        dest_dir="/tmp",
        total_size=1 * 1024 * 1024,
        low_impact=False
    ) is False

    # Samba path should trigger process worker regardless of size
    assert should_use_process_worker(
        sources=["/Volumes/smb_share/file.txt"],
        dest_dir="/tmp",
        total_size=100,
        low_impact=False
    ) is True
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_transfer_dispatcher.py`
Expected: FAIL with ModuleNotFoundError

- [ ] **Step 3: Implement TransferDispatcher logic**

```python
# src/atbcmder/core/transfer_dispatcher.py
"""Transfer Dispatcher selecting between QThread and Subprocess Worker."""
from __future__ import annotations

import sys
import subprocess
import os
import time
from PySide6.QtCore import QThread, Signal, QTimer
from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.copy_options import CopyOptions
from atbcmder.worker.ipc_protocol import serialize_ipc_message, deserialize_ipc_message, IPCMessageType

LARGE_FILE_THRESHOLD_BYTES = 100 * 1024 * 1024  # 100 MB

def should_use_process_worker(
    sources: list[str],
    dest_dir: str,
    total_size: int = 0,
    low_impact: bool = False,
) -> bool:
    if low_impact:
        return True
    if total_size >= LARGE_FILE_THRESHOLD_BYTES:
        return True
    for s in sources + [dest_dir]:
        if "smb" in s.lower() or "/volumes/" in s.lower() or s.startswith("vfs://"):
            return True
    return False

class ProcessTransferWorker(QThread):
    progress_detailed = Signal(str, float, float, int, int, float, float)
    finished = Signal(bool, str)

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool = False,
        options: CopyOptions | None = None,
        low_impact: bool = False,
    ) -> None:
        super().__init__()
        self.sources = sources
        self.dest_dir = dest_dir
        self.move = move
        self.options = options or CopyOptions()
        self.low_impact = low_impact
        self.process: subprocess.Popen | None = None

        # 100ms UI Rate Limiter Timer
        self._last_emit_time = 0.0

    def run(self) -> None:
        cmd = [sys.executable, "-m", "atbcmder.worker.process_main"]
        self.process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={"PYTHONPATH": "src"}
        )

        start_msg = serialize_ipc_message(
            IPCMessageType.COMMAND,
            {
                "cmd": "start",
                "sources": self.sources,
                "dest": self.dest_dir,
                "low_impact": self.low_impact,
            }
        )
        self.process.stdin.write(start_msg)
        self.process.stdin.flush()

        for line in self.process.stdout:
            try:
                _, payload = deserialize_ipc_message(line)
                evt = payload.get("evt")
                if evt == "progress":
                    now = time.time()
                    if now - self._last_emit_time >= 0.1:  # 100ms Rate Limit
                        self._last_emit_time = now
                        self.progress_detailed.emit(
                            payload.get("file", ""),
                            payload.get("bytes", 0),
                            payload.get("total_bytes", 0),
                            1, 1, 0.0, 0.0
                        )
                elif evt == "finished":
                    success = payload.get("success", False)
                    msg = payload.get("message", "")
                    self.finished.emit(success, msg)
                    break
            except Exception as e:
                self.finished.emit(False, str(e))
                break

    def cancel(self) -> None:
        if self.process and self.process.poll() is None:
            try:
                cancel_msg = serialize_ipc_message(IPCMessageType.COMMAND, {"cmd": "cancel"})
                self.process.stdin.write(cancel_msg)
                self.process.stdin.flush()
                time.sleep(0.2)
                if self.process.poll() is None:
                    self.process.kill()
            except Exception:
                if self.process:
                    self.process.kill()
```

- [ ] **Step 4: Run test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_transfer_dispatcher.py`
Expected: PASS

- [ ] **Step 5: Commit Task 5**

```bash
git add src/atbcmder/core/transfer_dispatcher.py tests/test_transfer_dispatcher.py
git commit -m "feat(core): implement TransferDispatcher and ProcessTransferWorker with 10Hz rate-limiting"
```

---

### Task 6: Full Integration & Regression Test Verification

**Files:**
- Test: `tests/test_full_samba_transfer_integration.py`

- [ ] **Step 1: Write integration test**

```python
# tests/test_full_samba_transfer_integration.py
import os
import time
from atbcmder.core.transfer_dispatcher import should_use_process_worker, ProcessTransferWorker

def test_full_isolated_transfer_flow(tmp_path, qtbot):
    src_file = tmp_path / "big_sample.mkv"
    src_file.write_bytes(b"Z" * 10 * 1024 * 1024)
    dest_dir = tmp_path / "destination"
    dest_dir.mkdir()

    worker = ProcessTransferWorker(
        sources=[str(src_file)],
        dest_dir=str(dest_dir),
        low_impact=True,
    )

    finished_results = []
    worker.finished.connect(lambda ok, msg: finished_results.append((ok, msg)))

    with qtbot.waitSignal(worker.finished, timeout=10000):
        worker.start()

    assert len(finished_results) == 1
    assert finished_results[0][0] is True
    copied_file = dest_dir / "big_sample.mkv"
    assert copied_file.exists()
    assert copied_file.stat().st_size == 10 * 1024 * 1024
```

- [ ] **Step 2: Run test suite to verify full suite passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: ALL PASS

- [ ] **Step 3: Commit Task 6**

```bash
git add tests/test_full_samba_transfer_integration.py
git commit -m "test(integration): add full integration test for process isolated transfer worker"
```
