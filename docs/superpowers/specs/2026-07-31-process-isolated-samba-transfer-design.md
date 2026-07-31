# Process-Isolated Out-of-Process File Transfer Engine Design

## Overview
When copying or moving large files (or operating on Samba/SMB remote network shares), network latency, packet loss, or OS SMB socket blocking frequently hangs the main GUI thread in file managers. In PySide6/Qt applications, this manifests as total UI freezing, unresponsiveness during background switching, and high GIL contention.

This design introduces a **Process-Isolated Transfer Engine** (`ProcessTransferWorker`) combined with **Main Thread Protection**, **10Hz Rate-Limited Progress Emissions**, **Adaptive Buffer Sizing**, and **Active Yielding/Speed Throttling**. This guarantees 100% GUI responsiveness regardless of disk or network conditions.

---

## 1. Architecture & Component Boundaries

### 1.1 Components Overview

```
src/atbcmder/
├── core/
│   ├── file_ops.py               # Retains lightweight QThread CopyMoveWorker (small local files)
│   ├── transfer_dispatcher.py    # [NEW] Dispatches file ops to QThread vs Subprocess worker
│   └── copy_options.py           # Extended CopyOptions (large file threshold, low-impact mode)
├── vfs/
│   └── dir_watcher.py            # [UPDATED] Mutes destination SMB/network directory during copy
├── worker/                       # [NEW] Isolated process transfer module
│   ├── __init__.py
│   ├── process_main.py           # Entry point for subprocess worker (Pure Python, no PySide6 GUI dep)
│   ├── io_engine.py              # IO engine with adaptive buffer, yield throttling, progress reporting
│   └── ipc_protocol.py           # Line-delimited JSON IPC protocol definition
└── ui/
    ├── copy_dialog.py            # Updated copy dialog with "Background Low-Impact Mode" option
    └── queue_dock.py             # Transfer queue UI displaying subprocess worker tasks
```

### 1.2 Dispatching Logic (`TransferDispatcher`)
When a file operation (copy/move) is initiated:
1. **Target Evaluation**:
   - If any source or destination is a Samba / SMB / VFS network path, **OR**
   - If any file size is larger than `large_file_threshold` (default `100 MB`, configurable in `atbcmder.xml`), **OR**
   - If user explicitly selected "Background / Low-Impact Mode" in the Copy Dialog:
   👉 **Dispatch to `ProcessTransferWorker` (Subprocess Engine)**.
2. **Lightweight Local Operations**:
   - If operating solely on local filesystem files under the size threshold without background mode:
   👉 **Dispatch to `CopyMoveWorker` (Internal QThread)**.

---

## 2. IPC Protocol & Main Thread Protection

### 2.1 IPC Protocol Specification (`ipc_protocol.py`)
Communication between Main GUI Process and Subprocess Worker uses line-delimited JSON (`stdin` / `stdout`).

- **Main -> Subprocess Commands**:
  - `{"cmd": "start", "sources": [...], "dest": "...", "options": {...}}`
  - `{"cmd": "pause"}` / `{"cmd": "resume"}`
  - `{"cmd": "cancel"}`
  - `{"cmd": "set_speed_limit", "limit_bps": 2097152}`
  - `{"cmd": "resolve_conflict", "resolution": "overwrite"}`

- **Subprocess -> Main Events**:
  - `{"evt": "progress", "file": "video.mkv", "bytes": 10485760, "total_bytes": 1073741824, "speed": 5242880, "eta": 204}`
  - `{"evt": "conflict", "file": "video.mkv", "type": "exists"}`
  - `{"evt": "log", "level": "info", "msg": "..."}`
  - `{"evt": "finished", "success": true, "message": "Operation completed successfully"}`

### 2.2 Main Thread Anti-Freeze Protection
1. **100ms (10Hz) Rate Limiter**:
   IPC progress events are buffered in `ProcessTransferWorker`. Qt GUI updates occur at a maximum frequency of 10Hz (every 100ms), eliminating GUI repainting overhead.
2. **DirWatcher Destination Muting**:
   During active writes to network/SMB destinations, `DirWatcher` temporarily ignores events for `dest_dir`. Main thread will **never** perform synchronous `os.stat` or `os.listdir` calls on the remote share while a copy is in progress.
3. **Instant Force Kill (Emergency Cancellation)**:
   If network disconnection causes the subprocess socket to freeze, clicking "Cancel" in GUI sends `cmd: cancel`. If worker process fails to exit within 2.0 seconds, main process executes `subprocess.kill()`. Cancellation responds immediately without locking up GUI threads.

---

## 3. Adaptive Buffer, Active Yielding & Speed Throttling

### 3.1 Adaptive Buffer Strategy
The Subprocess `IOEngine` adjusts read/write chunk sizes based on destination filesystem:
- **Local Disk -> Local Disk**: `256 KB` ~ `512 KB` for maximum throughput.
- **Samba / Network Shares**: `64 KB` ~ `128 KB` for minimal socket lock time per read/write call, ensuring prompt signal/cancellation processing.

### 3.2 Active Yielding & Throttling Modes
- **Smooth Mode (Default)**: `time.sleep(0.001)` (1ms) between chunk writes to release Python GIL and yield CPU/IO scheduler.
- **Low-Impact / Background Mode**: `time.sleep(0.015)` (15ms) between chunk writes. Reduces I/O and network socket saturation, keeping system and GUI completely smooth.
- **Token Bucket Speed Limiter**: Enables precise maximum bandwidth control (e.g. limit to 2 MB/s).

---

## 4. Testing & Verification Plan

1. **Unit Tests**:
   - `tests/test_ipc_protocol.py`: Test serialization and deserialization of commands/events.
   - `tests/test_transfer_dispatcher.py`: Test dispatch logic (size threshold, VFS paths, background flag).
   - `tests/test_process_main.py`: Test end-to-end subprocess worker copy/move execution, pause, resume, cancel.
2. **Integration Verification**:
   - Test copying a >100MB file via subprocess worker.
   - Test copying to simulated slow / high-latency path with active UI interaction to verify 0% GUI lag.
   - Run full pytest test suite to ensure no regressions (`PYTHONPATH=src pytest tests/`).
