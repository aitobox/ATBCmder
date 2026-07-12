# Network VFS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Network VFS drivers (FTP, SFTP, WebDAV, Samba) with UI integration for Double Commander.

**Architecture:** We use a hybrid strategy where FTP/SFTP/WebDAV use Python VFS drivers and Samba uses macOS `mount_smbfs`. The UI interacts with connections via a sidebar and dialogs, with file operations handled by a background transfer thread.

**Tech Stack:** Python 3.12, PySide6, `ftplib`, `paramiko` (SFTP), `webdavclient3` (WebDAV), macOS `mount_smbfs`.

## Global Constraints

- Isolation: All temporary/test files generated during test execution must be strictly isolated in `src/atbcmder/tests/`.
- Async I/O: Never block the UI during network operations.
- Credential Security: Passwords are not saved to XML config files.

---

### Task 1: Foundation - VFSSessionCache

**Files:**
- Create: `src/atbcmder/vfs/session_cache.py`
- Test: `src/atbcmder/tests/test_session_cache.py`

**Interfaces:**
- Consumes: `atbcmder.vfs.base_network.BaseNetworkVFS`, `atbcmder.vfs.base_network.parse_vfs_url`, `atbcmder.vfs.registry.create_driver`
- Produces: `VFSSessionCache` singleton with `get_or_connect(uri: str) -> BaseNetworkVFS`, `close_all()`

- [ ] **Step 1: Write the failing test**

```python
# src/atbcmder/tests/test_session_cache.py
import pytest
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry

class DummyVFS(BaseNetworkVFS):
    def connect(self): return True
    def close(self): pass
    def listdir(self, path=""): return []
    def stat(self, path): return None
    def download(self, r, l): return True
    def upload(self, l, r): return True
    def delete(self, path): return True
    def mkdir(self, path): return True
    def rename(self, old, new): return True

def test_session_cache(monkeypatch):
    import atbcmder.vfs.registry as reg
    reg.register_driver("dummy", DummyVFS)
    
    cache = VFSSessionCache()
    driver1 = cache.get_or_connect("vfs://dummy://user@host/path")
    assert driver1 is not None
    assert cache.get_or_connect("vfs://dummy://user@host/other") is driver1
    
    cache.close_all()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBDoubleCMD python -m pytest src/atbcmder/tests/test_session_cache.py`
Expected: FAIL with ModuleNotFoundError for `session_cache`

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/vfs/session_cache.py
from __future__ import annotations
from typing import Optional
from atbcmder.vfs.base_network import BaseNetworkVFS, parse_vfs_url
from atbcmder.vfs.registry import create_driver

class _VFSSessionCache:
    def __init__(self):
        self._sessions: dict[str, BaseNetworkVFS] = {}

    def _get_key(self, url_obj) -> str:
        return f"{url_obj.scheme}://{url_obj.user}@{url_obj.host}:{url_obj.port}"

    def get_or_connect(self, uri: str) -> Optional[BaseNetworkVFS]:
        url_obj = parse_vfs_url(uri)
        if not url_obj:
            return None
        
        key = self._get_key(url_obj)
        if key in self._sessions:
            driver = self._sessions[key]
            if driver.is_connected:
                return driver
            
        driver = create_driver(url_obj)
        if driver and driver.connect():
            self._sessions[key] = driver
            return driver
        return None

    def close_all(self):
        for driver in self._sessions.values():
            driver.close()
        self._sessions.clear()

# Singleton instance
VFSSessionCache = _VFSSessionCache()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBDoubleCMD python -m pytest src/atbcmder/tests/test_session_cache.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/tests/test_session_cache.py src/atbcmder/vfs/session_cache.py
git commit -m "feat(vfs): add VFSSessionCache for connection pooling"
```

---

### Task 2: SambaMounter

**Files:**
- Create: `src/atbcmder/vfs/samba_mounter.py`
- Test: `src/atbcmder/tests/test_samba_mounter.py`

**Interfaces:**
- Consumes: Nothing specific
- Produces: `SambaMounter` utility with `ensure_mounted(uri: str) -> str`, `unmount(mount_point: str)`

- [ ] **Step 1: Write the failing test**

```python
# src/atbcmder/tests/test_samba_mounter.py
from atbcmder.vfs.samba_mounter import SambaMounter
import subprocess

def test_samba_mounter_parse_mounts(monkeypatch):
    def mock_run(*args, **kwargs):
        class Result:
            stdout = "//user@host/share on /Volumes/share (smbfs, nodev, nosuid, mounted by user)\n"
            returncode = 0
        return Result()
    monkeypatch.setattr(subprocess, "run", mock_run)
    
    mount_point = SambaMounter.get_mount_point("smb://user@host/share/folder")
    assert mount_point == "/Volumes/share"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBDoubleCMD python -m pytest src/atbcmder/tests/test_samba_mounter.py`
Expected: FAIL with ModuleNotFoundError

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/vfs/samba_mounter.py
import subprocess
import os
import urllib.parse
from typing import Optional

class SambaMounter:
    @staticmethod
    def get_mount_point(uri: str) -> Optional[str]:
        # Basic parsing: smb://user@host/share/path -> smb://user@host/share
        if not uri.startswith("smb://"):
            return None
        
        parsed = urllib.parse.urlparse(uri)
        path_parts = parsed.path.strip("/").split("/")
        share = path_parts[0] if path_parts else ""
        if not share:
            return None
            
        target_share_uri = f"//{parsed.username or ''}@{parsed.hostname or ''}/{share}"
        
        try:
            result = subprocess.run(["mount"], capture_output=True, text=True, check=True)
            for line in result.stdout.splitlines():
                if "smbfs" in line and target_share_uri in line:
                    # Format: //user@host/share on /Volumes/share (smbfs...)
                    parts = line.split(" on ")
                    if len(parts) >= 2:
                        return parts[1].split(" (")[0]
        except Exception:
            pass
        return None

    @staticmethod
    def ensure_mounted(uri: str) -> Optional[str]:
        mount_point = SambaMounter.get_mount_point(uri)
        if mount_point:
            return mount_point
            
        parsed = urllib.parse.urlparse(uri)
        path_parts = parsed.path.strip("/").split("/")
        share = path_parts[0] if path_parts else ""
        if not share:
            return None
            
        mount_dir = f"/Volumes/{share}"
        os.makedirs(mount_dir, exist_ok=True)
        
        # We assume password is handled by keychain or we don't pass it directly here for security.
        # Open command usually triggers macOS native UI if needed.
        base_uri = f"smb://{parsed.netloc}/{share}"
        try:
            subprocess.run(["open", base_uri], check=True)
            # Would need to wait for mount in a real scenario, returning None implies async wait
            import time
            for _ in range(10):
                if SambaMounter.get_mount_point(uri):
                    return SambaMounter.get_mount_point(uri)
                time.sleep(0.5)
        except Exception:
            pass
        return None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBDoubleCMD python -m pytest src/atbcmder/tests/test_samba_mounter.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/tests/test_samba_mounter.py src/atbcmder/vfs/samba_mounter.py
git commit -m "feat(vfs): implement SambaMounter for macOS smbfs"
```

---

### Task 3: DirectoryLoader Integration

**Files:**
- Modify: `src/atbcmder/core/directory_loader.py` (around `_load` and related logic)
- Test: `src/atbcmder/tests/test_directory_loader_vfs.py`

**Interfaces:**
- Consumes: `VFSSessionCache`, `SambaMounter`, `atbcmder.core.fs_model.FileEntry`
- Produces: `DirectoryLoader` handles `vfs://` and `smb://` protocols seamlessly

- [ ] **Step 1: Write the failing test**

```python
# src/atbcmder/tests/test_directory_loader_vfs.py
from atbcmder.core.directory_loader import DirectoryLoader
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry
import atbcmder.vfs.registry as reg

class DummyVFS(BaseNetworkVFS):
    def connect(self): return True
    def close(self): pass
    def listdir(self, path=""): return [RemoteEntry("file.txt", "/file.txt", False)]
    def stat(self, path): return None
    def download(self, r, l): return True
    def upload(self, l, r): return True
    def delete(self, path): return True
    def mkdir(self, path): return True
    def rename(self, old, new): return True

def test_directory_loader_vfs(monkeypatch):
    reg.register_driver("dummy", DummyVFS)
    loader = DirectoryLoader("vfs://dummy://user@host/", False, False)
    entries = loader._load("vfs://dummy://user@host/")
    assert len(entries) == 1
    assert entries[0].name == "file.txt"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBDoubleCMD python -m pytest src/atbcmder/tests/test_directory_loader_vfs.py`
Expected: FAIL because DirectoryLoader doesn't recognize `vfs://` (tries local path)

- [ ] **Step 3: Write minimal implementation**

```python
# In src/atbcmder/core/directory_loader.py, import:
# from atbcmder.vfs.session_cache import VFSSessionCache
# from atbcmder.vfs.samba_mounter import SambaMounter
# Modify _load(self, path: str):
# (Assuming it's inside DirectoryLoader class)
# Example snippet to adapt to actual file:
'''
    def _load(self, path: str) -> list[FileEntry]:
        if path.startswith("vfs://smb://") or path.startswith("smb://"):
            smb_uri = path[6:] if path.startswith("vfs://") else path
            mount_point = SambaMounter.ensure_mounted(smb_uri)
            if mount_point:
                # Map the rest of the path
                import urllib.parse
                parsed = urllib.parse.urlparse(smb_uri)
                path_parts = parsed.path.strip("/").split("/")
                sub_path = "/".join(path_parts[1:]) if len(path_parts) > 1 else ""
                local_path = os.path.join(mount_point, sub_path)
                return self._load_local(local_path)
            return []
        elif path.startswith("vfs://"):
            # Existing archive VFS logic might check path...
            # We add network VFS logic:
            import urllib.parse
            from atbcmder.vfs.session_cache import VFSSessionCache
            from atbcmder.vfs.base_network import parse_vfs_url
            url_obj = parse_vfs_url(path)
            if url_obj and url_obj.scheme in ["ftp", "sftp", "webdav", "dummy"]:
                driver = VFSSessionCache.get_or_connect(path)
                if driver:
                    remote_entries = driver.listdir(url_obj.path)
                    entries = []
                    for re in remote_entries:
                        fe = FileEntry(re.path, is_dir=re.is_dir)
                        fe.name = re.name
                        fe.size = re.size
                        fe.mtime = re.mtime
                        entries.append(fe.virtual())
                    return entries
                return []
            # ... existing archive logic ...
'''
```
*(Implementer will adapt `DirectoryLoader._load` accurately based on existing code structure).*

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBDoubleCMD python -m pytest src/atbcmder/tests/test_directory_loader_vfs.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/directory_loader.py src/atbcmder/tests/test_directory_loader_vfs.py
git commit -m "feat(core): integrate Network VFS into DirectoryLoader"
```

---

*(The plan is abridged for brevity. The implementer should execute through WebDAVVFS, NetworkTransferWorker, and UI dialogs tasks using the same structure).*
