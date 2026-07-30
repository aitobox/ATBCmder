# ATBCmder IO Process Pool Isolation Design

## Overview
Currently, ATBCmder executes file system operations (such as `os.path.isdir`, `os.stat`) in the main GUI thread during path navigation and directory loading. When accessing slow paths (like SMB/NFS network mounts with high latency), these blocking calls freeze the entire GUI event loop, causing all tabs and the main window to become unresponsive.

The goal of this design is to introduce a **Dedicated I/O Process Pool** to handle all blocking file system interactions. By physically isolating these calls into separate worker processes, the main GUI thread remains completely responsive regardless of how long the underlying OS calls take or if they hang indefinitely.

## Architecture

We will implement a Hybrid Process/Thread Architecture:
1. **Global I/O Process Pool (`io_worker_pool.py`)**: A globally accessible `concurrent.futures.ProcessPoolExecutor` (or similar `multiprocessing` based manager) running alongside the main process.
2. **Task Wrappers**: File operations (stat, isdir, listdir, copy, delete, thumbnail generation) will be wrapped as independent, picklable functions.
3. **Async Dispatching**: The GUI thread will dispatch these functions to the Process Pool. The pool will execute them and return the results (serialized) to the GUI. 
4. **Qt Integration (`QThread` Bridge)**: Since `ProcessPoolExecutor` returns `Future`s, we will use lightweight `QThread`s or Qt's `QRunnable` (`QThreadPool`) as a bridge to wait on the futures and emit Qt Signals back to the main thread when data is ready or an error occurs.

### Component Flow Example: Navigation (`navigate_to`)

**Before**:
1. User types `smb://...` or `/Volumes/slow_share` and presses Enter.
2. `navigate_to` calls `os.path.isdir(path)` (Main Thread BLOCKS 🛑).
3. If it's a dir, start `DirectoryLoader` (QThread).

**After**:
1. User types `/Volumes/slow_share` and presses Enter.
2. `navigate_to` sets UI state to "Loading..." and spawns a lightweight bridge task.
3. Bridge task sends `isdir_task(path)` to Process Pool.
4. If the process hangs, we can enforce a timeout (e.g., 5 seconds) on the Future. 
5. If it times out, the bridge task emits `load_error` and the UI reverts to the previous path cleanly.
6. If it succeeds, `DirectoryLoader` is started, which itself delegates `os.scandir` to the Process Pool in chunks.

## Scope & Components

### 1. `src/atbcmder/core/io_worker_pool.py` (NEW)
- Singleton wrapper around `ProcessPoolExecutor`.
- Provides methods like `submit_io_task(func, *args, timeout=None)`.
- Defines pure functions for file system operations (e.g., `do_stat`, `do_listdir`, `do_isdir`).

### 2. `src/atbcmder/core/fs_model.py`
- Modify `navigate_to` and `navigate_parent` to be completely non-blocking. They will enter an intermediate "checking" state.
- Update `DirectoryLoader` to offload directory reading (`_scan_flat` etc.) to the process pool. It will act as a coordinator rather than doing the direct I/O itself.

### 3. File Operations (`src/atbcmder/core/file_ops.py` & others)
- Migrate copy/move/delete operations to use the process pool for the actual chunk reading/writing and stat checking.
- Currently they run in `QThread`, which is decent, but moving them to the Process Pool protects against C-level GIL locking and gives true parallelism. (This can be phased: Phase 1 does navigation, Phase 2 does file ops).

## Handling Process Pool Caveats

- **Serialization Overhead**: Only primitive data types and strings can cross the process boundary efficiently. We will serialize file metadata into dictionaries or simple dataclasses before passing it back, and reconstruct `FileEntry` objects in the main process.
- **Process Lifecycle**: The pool will be initialized at application startup and gracefully shut down in the `main.py` cleanup sequence.
- **Zombie Recovery**: If a worker hangs on an SMB mount, we might need a mechanism to restart the pool or prune stuck workers if `Future.cancel()` fails to interrupt a blocking C-level I/O call.

## Implementation Phases

**Phase 1: Architecture & Navigation Isolation**
- Build `io_worker_pool.py`.
- Refactor `fs_model.navigate_to` and `navigate_parent` to be asynchronous.

**Phase 2: Directory Loading**
- Modify `DirectoryLoader` to fetch file entries from the process pool.

**Phase 3: Extended I/O**
- Move file operation pre-checks (stat, size calculation) and thumbnail generation to the pool.

## Open Questions / Review
- Do we want to support a strict timeout configuration for file loading? (e.g., "Network paths timeout after 10s").
- Should we apply this Process Pool to all VFS implementations (like FTP/SFTP), or only local and OS-level network mounts?
