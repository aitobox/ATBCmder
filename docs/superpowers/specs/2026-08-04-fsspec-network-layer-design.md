# Design Document: Phase 1 — fsspec Network Layer & Filesystem Refactoring

## Overview

This document specifies Phase 1 of the virtual filesystem (VFS) refactoring for ATBCmder.
The core goal of Phase 1 is interface unification across local files, remote network protocols (SFTP, SMB, WebDAV, FTP), and archive files (ZIP, TAR, 7Z).
All file panel directory listing, file copy/move, and clipboard operations stop calling direct `os`, `shutil`, `ftplib`, or `smbprotocol` methods, and instead operate through `fsspec.AbstractFileSystem`.

## Architecture & System Design

### 1. VFSManager Singleton (`src/atbcmder/vfs/vfs_manager.py`)

`VFSManager` serves as the global entry point for retrieving `fsspec.AbstractFileSystem` handles and clean internal paths.

```python
import threading
import fsspec
from typing import Tuple, Dict, Any, Optional

class VFSManager:
    """Singleton manager for fsspec filesystem handles with connection caching."""
    _instance: Optional['VFSManager'] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._fs_cache: Dict[str, fsspec.AbstractFileSystem] = {}
        self._cache_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> 'VFSManager':
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def get_fs(self, url_or_path: str, options: Optional[Dict[str, Any]] = None) -> Tuple[fsspec.AbstractFileSystem, str]:
        """Resolves a local path or vfs:// URI into (fsspec_filesystem, clean_path)."""
        options = options or {}
        scheme, cache_key, fs_options, clean_path = self._parse_url_or_path(url_or_path, options)

        with self._cache_lock:
            if cache_key not in self._fs_cache:
                self._fs_cache[cache_key] = fsspec.filesystem(scheme, **fs_options)
            return self._fs_cache[cache_key], clean_path

    def _parse_url_or_path(self, url_or_path: str, options: Dict[str, Any]) -> Tuple[str, str, Dict[str, Any], str]:
        # Maps file://, vfs://sftp://, vfs://smb://, vfs://webdav://, vfs://ftp://, and zip:// to fsspec scheme & params
        ...
```

### 2. PySide6 Data Model Refactoring (`VfsTableModel` & `DirectoryFetchWorker`)

The double-panel QAbstractTableModel (`fs_model.py`) is refactored into an asynchronous model.

#### `DirectoryFetchWorker(QThread)`
- **Role**: Executes `details = fs.ls(clean_path, detail=True)` in a background thread.
- **Signals**:
  - `fetch_started(fetch_id: int)`
  - `fetch_finished(fetch_id: int, path: str, entries: list[FileEntry])`
  - `fetch_failed(fetch_id: int, error_msg: str)`

#### `VfsTableModel(QAbstractTableModel)`
- **UI State**: Manages loading state `_is_loading: bool`. While active, `QTableView` displays a non-blocking loading status/spinner overlay.
- **Model Reset**: On `fetch_finished`, matches `fetch_id`, invokes `beginResetModel()`, updates `self._entries`, and calls `endResetModel()`.
- **Error Handling**: On `fetch_failed`, emits `model_error(error_msg)` signal for toast notification on `MainWindow` without freezing or crashing UI.

### 3. Unified Streaming Copy & Progress Pipeline (`StreamCopyWorker`)

File transfers between any source (`src_fs`) and destination (`dst_fs`) use a chunked byte stream pipeline.

```python
def stream_copy_file(
    src_fs: fsspec.AbstractFileSystem,
    src_path: str,
    dst_fs: fsspec.AbstractFileSystem,
    dst_path: str,
    chunk_size: int = 4 * 1024 * 1024,
    progress_callback = None
) -> None:
    with src_fs.open(src_path, "rb") as f_in:
        with dst_fs.open(dst_path, "wb") as f_out:
            while chunk := f_in.read(chunk_size):
                f_out.write(chunk)
                if progress_callback:
                    progress_callback(len(chunk))
```

#### `StreamCopyWorker(QThread)`
- **Role**: Executes multi-file or directory recursive copy/move tasks.
- **Signals**:
  - `progress_updated(copied_bytes: int, total_bytes: int, current_filename: str, speed_bytes_sec: float)`
  - `file_finished(src_path: str)`
  - `operation_completed(success: bool, message: str)`
  - `operation_failed(error_msg: str)`

### 4. Dependencies & Scheme Mapping

| Scheme | Library | fsspec Class |
| :--- | :--- | :--- |
| `file` / local | `fsspec` core | `fsspec.implementations.local.LocalFileSystem` |
| `sftp` | `paramiko` | `fsspec.implementations.sftp.SFTPFileSystem` |
| `smb` | `smbprotocol` | `smbprotocol.fsspec.SMBFileSystem` |
| `webdav` | `webdav4` | `webdav4.fsspec.WebDAVFileSystem` |
| `ftp` | `fsspec` core | `fsspec.implementations.ftp.FTPFileSystem` |
| `zip` / archive | `fsspec` core | `fsspec.implementations.zip.ZipFileSystem` |

## Verification Plan

### Automated Tests
1. **`tests/test_vfs_manager.py`**:
   - Test URI parsing (`file://`, `vfs://sftp://`, `vfs://smb://`, `vfs://webdav://`, `vfs://ftp://`).
   - Test cache key generation and singleton instance reuse.
2. **`tests/test_vfs_table_model.py`**:
   - Test async directory fetch worker using `fsspec.implementations.memory.MemoryFileSystem`.
   - Verify model signals (`beginResetModel`/`endResetModel`) and loading flag behavior.
3. **`tests/test_stream_copy.py`**:
   - Test cross-filesystem streaming copy with 4MB chunking between `MemoryFileSystem` instances.
   - Verify progress callback emissions.
4. **Full Test Suite**:
   - Execute `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ --ignore=tests/codereview`.

### Manual Verification
- Verify dual-panel browsing, loading spinner, and cross-protocol file copy in ATBCmder GUI.
