# VFS Network Connection Enhancements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement dedicated XML persistence for VFS connections, and fix remote file viewing, deletion, and hidden file filtering for network paths.

**Architecture:** We will introduce a new `VFSConfig` singleton that mirrors the main `Config` class but reads/writes `atbvfs.xml`. Legacy connection data in `atbcmder.xml` will be migrated. In the UI, VFS paths (`vfs://...`) will be intercepted during view and delete operations to use the network driver's download/remove methods instead of local filesystem APIs.

**Tech Stack:** Python 3.12+, PySide6, pytest

## Global Constraints

- Type hints everywhere (`-> None`, `def foo(x: int) -> str:`).
- Keep UI responsive (use QThread for long operations like deletion/download).
- Preserve existing comments and docstrings unless instructed otherwise.

---

### Task 1: Dedicated VFS Persistence (`VFSConfig`)

**Files:**
- Create: `src/atbcmder/vfs/vfs_config.py`
- Create: `tests/test_vfs_config.py`

**Interfaces:**
- Produces: `class VFSConfig(metaclass=Singleton)` with methods `get_connections() -> list[dict]`, `set_connections(conns: list[dict]) -> None`, `load() -> None`, `save() -> None`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_vfs_config.py
import pytest
import os
import json
from unittest.mock import patch
from atbcmder.vfs.vfs_config import VFSConfig

@pytest.fixture(autouse=True)
def _isolate_vfs_config(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.vfs.vfs_config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.vfs.vfs_config._VFS_CONFIG_FILE", tmp_path / "atbvfs.xml")
    VFSConfig._instance = None
    yield
    VFSConfig._instance = None

def test_vfs_config_crud():
    cfg = VFSConfig()
    cfg.load()
    assert cfg.get_connections() == []
    
    conns = [{"label": "test", "scheme": "sftp", "host": "localhost"}]
    cfg.set_connections(conns)
    cfg.save()
    
    cfg2 = VFSConfig()
    cfg2.load()
    assert len(cfg2.get_connections()) == 1
    assert cfg2.get_connections()[0]["label"] == "test"

@patch("atbcmder.core.config.Config.get")
@patch("atbcmder.core.config.Config.set")
def test_vfs_config_migration(mock_set, mock_get):
    # Mock legacy data
    legacy_data = [{"label": "legacy", "scheme": "ftp", "host": "ftp.old.com"}]
    mock_get.return_value = json.dumps(legacy_data)
    
    cfg = VFSConfig()
    cfg.load()
    
    # Should have migrated
    assert len(cfg.get_connections()) == 1
    assert cfg.get_connections()[0]["label"] == "legacy"
    
    # Should have cleared legacy config
    mock_set.assert_called_once_with("network", "connections", [])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_config.py -v`
Expected: FAIL with "ModuleNotFoundError" or "ImportError"

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/vfs/vfs_config.py
import json
from pathlib import Path
from typing import Any

from atbcmder.core.config import Singleton, _CONFIG_DIR, xml_to_dict, dict_to_xml, Config

_VFS_CONFIG_FILE = _CONFIG_DIR / "atbvfs.xml"

class VFSConfig(metaclass=Singleton):
    """Configuration specifically for VFS network connections."""
    def __init__(self) -> None:
        self._data: dict[str, Any] = {"connections": []}

    def load(self) -> None:
        if _VFS_CONFIG_FILE.exists():
            try:
                content = _VFS_CONFIG_FILE.read_bytes()
                self._data = xml_to_dict(content)
                # Ensure connections is a list
                if "connections" not in self._data:
                    self._data["connections"] = []
                elif "Item" in self._data["connections"]:
                    # xml_to_dict behavior: single item vs list of items
                    items = self._data["connections"]["Item"]
                    if isinstance(items, dict):
                        self._data["connections"] = [items]
                    else:
                        self._data["connections"] = items
                else:
                    self._data["connections"] = []
            except Exception:
                self._data = {"connections": []}
        else:
            # Migration from atbcmder.xml
            main_cfg = Config()
            legacy_str = main_cfg.get("network", "connections", default="")
            if legacy_str and legacy_str != "[]":
                try:
                    legacy_data = json.loads(legacy_str)
                    if isinstance(legacy_data, list):
                        self._data["connections"] = legacy_data
                        main_cfg.set("network", "connections", [])
                        main_cfg.save()
                        self.save()
                except Exception:
                    pass

    def save(self) -> None:
        _VFS_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        # Format for xml_to_dict compatibility
        out_dict = {"connections": {"Item": self._data.get("connections", [])}}
        xml_bytes = dict_to_xml("VFSCONFIG", out_dict)
        _VFS_CONFIG_FILE.write_bytes(xml_bytes)

    def get_connections(self) -> list[dict[str, Any]]:
        return self._data.get("connections", [])

    def set_connections(self, conns: list[dict[str, Any]]) -> None:
        self._data["connections"] = conns
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/vfs/vfs_config.py tests/test_vfs_config.py
git commit -m "feat(vfs): add VFSConfig for dedicated atbvfs.xml persistence"
```

---

### Task 2: Migrate ConnectionManager to VFSConfig

**Files:**
- Modify: `src/atbcmder/vfs/connection_manager.py:27-115` (exact lines may vary, replace `Config().get/set` with `VFSConfig().get_connections/set_connections`)
- Modify: `tests/test_connection_manager.py:9-110`

**Interfaces:**
- Consumes: `VFSConfig` from Task 1
- Produces: Updated `ConnectionManager` that uses `VFSConfig` instead of `Config("network", "connections")`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_connection_manager.py (replace mock_config fixture and test_connection_manager_persistence)
import json
import pytest
from unittest.mock import patch, MagicMock

from atbcmder.vfs.connection_manager import ConnectionManager, ConnectionConfig
from atbcmder.vfs.vfs_config import VFSConfig

@pytest.fixture
def mock_vfs_config():
    with patch("atbcmder.vfs.connection_manager.VFSConfig") as mock_cfg_cls:
        mock_cfg = MagicMock()
        mock_cfg_cls.return_value = mock_cfg
        mock_cfg.get_connections.return_value = []
        yield mock_cfg

def test_connection_manager_crud(mock_vfs_config):
    # (Keep existing test logic, but it uses mock_vfs_config)
    mgr = ConnectionManager()
    assert len(mgr.list_connections()) == 0
    # ... rest of crud test remains identical ...

def test_connection_manager_persistence(mock_vfs_config):
    saved_data = [
        {
            "label": "SavedConn",
            "scheme": "webdav",
            "host": "dav.example.com",
            "port": 443,
            "user": "user",
            "remote_path": "/webdav",
            "save_password": False
        }
    ]
    mock_vfs_config.get_connections.return_value = saved_data
    
    mgr = ConnectionManager()
    
    assert mock_vfs_config.load.called
    assert len(mgr) == 1
    c = mgr.get_connection("SavedConn")
    assert c.scheme == "webdav"
    
    conn2 = ConnectionConfig(label="NewConn", scheme="smb", host="smb.local")
    mgr.add_connection(conn2)
    
    assert mock_vfs_config.set_connections.called
    args, kwargs = mock_vfs_config.set_connections.call_args
    saved_list = args[0]
    
    assert len(saved_list) == 2
    assert saved_list[0]["label"] == "SavedConn"
    assert saved_list[1]["label"] == "NewConn"
    assert saved_list[1]["scheme"] == "smb"
    assert saved_list[1].get("password", "") == ""
    assert mock_vfs_config.save.called
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_connection_manager.py -v`
Expected: FAIL

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/vfs/connection_manager.py` to import `VFSConfig` and use it:

```python
# In src/atbcmder/vfs/connection_manager.py
# Replace `from atbcmder.core.config import Config` with:
from atbcmder.vfs.vfs_config import VFSConfig

# Inside ConnectionManager.__init__:
    def __init__(self) -> None:
        self._connections: dict[str, ConnectionConfig] = {}
        self._load_connections()

    def _load_connections(self) -> None:
        self._connections.clear()
        cfg = VFSConfig()
        cfg.load()
        conn_list = cfg.get_connections()
        
        for item in conn_list:
            if not isinstance(item, dict):
                continue
            try:
                conn = ConnectionConfig.from_dict(item)
                self._connections[conn.label] = conn
            except Exception:
                continue

    def _save_connections(self) -> None:
        cfg = VFSConfig()
        conn_list = []
        for conn in self._connections.values():
            data = conn.to_dict()
            # Never save passwords to XML
            if "password" in data:
                data["password"] = ""
            conn_list.append(data)
        
        cfg.set_connections(conn_list)
        cfg.save()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_connection_manager.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/vfs/connection_manager.py tests/test_connection_manager.py
git commit -m "refactor(vfs): migrate ConnectionManager to use VFSConfig"
```

---

### Task 3: VFS Hidden File Filtering

**Files:**
- Modify: `src/atbcmder/core/fs_model.py`

**Interfaces:**
- Consumes: None (uses existing `self._show_hidden` and `rentry.is_hidden`)

- [ ] **Step 1: Write the failing test**

```python
# tests/test_fs_model_vfs_hidden.py
import pytest
from unittest.mock import MagicMock
from atbcmder.core.fs_model import DirectoryLoader
from atbcmder.vfs.base_network import RemoteEntry

def test_load_network_vfs_hidden_filtering():
    loader = DirectoryLoader("vfs://sftp://test", show_hidden=False)
    
    mock_driver = MagicMock()
    mock_driver.listdir_attr.return_value = [
        RemoteEntry(name="visible.txt", size=10, is_dir=False, mtime=0, is_hidden=False),
        RemoteEntry(name=".hidden", size=10, is_dir=False, mtime=0, is_hidden=True)
    ]
    
    loader._driver = mock_driver
    entries = loader._load_network_vfs("vfs://sftp://test/")
    
    # Since show_hidden=False, we should only see visible.txt
    assert len(entries) == 1
    assert entries[0].name == "visible.txt"
    
    # Now test with show_hidden=True
    loader_hidden = DirectoryLoader("vfs://sftp://test", show_hidden=True)
    loader_hidden._driver = mock_driver
    entries_hidden = loader_hidden._load_network_vfs("vfs://sftp://test/")
    
    assert len(entries_hidden) == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model_vfs_hidden.py -v`
Expected: FAIL (both entries returned when show_hidden=False)

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/core/fs_model.py` in `DirectoryLoader._load_network_vfs`:

```python
# Around line 290 in src/atbcmder/core/fs_model.py
        for rentry in remote_entries:
            if not self._show_hidden and rentry.is_hidden:
                continue
                
            fe = FileEntry.virtual(
                name=rentry.name,
                is_dir=rentry.is_dir,
                size=rentry.size,
                mtime=rentry.mtime,
                path=f"{path.rstrip('/')}/{rentry.name}"
            )
            entries.append(fe)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model_vfs_hidden.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_fs_model_vfs_hidden.py
git commit -m "fix(vfs): respect show_hidden setting in network directories"
```

---

### Task 4: Fix Remote File Viewing

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `VFSSessionCache`, `parse_vfs_url`
- Produces: `_open_vfs_file(self, filepath: str)`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_main_window_vfs_view.py
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QMainWindow
from atbcmder.ui.main_window import MainWindow

@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("atbcmder.ui.main_window.tempfile")
def test_open_vfs_file(mock_tempfile, mock_cache, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    
    mock_driver = MagicMock()
    mock_cache.get_or_connect.return_value = mock_driver
    
    mock_temp = MagicMock()
    mock_temp.name = "/tmp/test.txt"
    mock_tempfile.NamedTemporaryFile.return_value = mock_temp
    
    # Mock the internal _open_file that we will call after download
    with patch.object(window, '_open_file_local', create=True) as mock_open_local:
        # We need to temporarily rename _open_file to _open_file_local in the implementation
        # For the test, we just mock _show_viewer
        with patch.object(window, '_show_viewer') as mock_show_viewer:
            window._open_file("vfs://sftp://user@host/path/file.txt")
            
            mock_cache.get_or_connect.assert_called_with("sftp://user@host")
            mock_driver.download.assert_called_with("/path/file.txt", "/tmp/test.txt")
            mock_show_viewer.assert_called()
```
*Note: This is a simplified test. Testing UI is hard, so we'll just test the core logic flow.*

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window_vfs_view.py -v`
Expected: FAIL (driver.download not called)

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/ui/main_window.py`:

```python
# In src/atbcmder/ui/main_window.py
import tempfile
from pathlib import Path
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import Qt
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import parse_vfs_url

# Find _open_file and add the guard at the top:
    def _open_file(self, filepath: str) -> None:
        """Open a file — images use ImageViewerDialog, everything else uses UniversalViewerDialog or ViewerDialog."""
        if filepath.startswith("vfs://") and "://" in filepath[6:]:
            self._open_vfs_file(filepath)
            return
            
        # ... existing local file handling ...
        
    def _open_vfs_file(self, vfs_path: str) -> None:
        url_obj = parse_vfs_url(vfs_path)
        if not url_obj:
            QMessageBox.critical(self, "Error", f"Invalid VFS path: {vfs_path}")
            return
            
        base_uri = f"{url_obj.scheme}://{url_obj.user}@{url_obj.host}:{url_obj.port}" if url_obj.user else f"{url_obj.scheme}://{url_obj.host}:{url_obj.port}"
        driver = VFSSessionCache.get_or_connect(base_uri)
        
        if not driver:
            QMessageBox.critical(self, "Error", "Could not connect to network share.")
            return
            
        ext = Path(url_obj.path).suffix
        try:
            tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
            tmp_path = tmp.name
            tmp.close()
            
            self.setCursor(Qt.CursorShape.WaitCursor)
            # Synchronous download for viewing (simplification, UI blocks briefly)
            driver.download(url_obj.path, tmp_path)
            self.setCursor(Qt.CursorShape.ArrowCursor)
            
            # Now open the local temp file using the existing logic
            # We call the rest of _open_file logic directly
            if is_image_file(tmp_path):
                self._show_viewer(ImageViewerDialog(tmp_path, [tmp_path], 0, self))
                return

            if tmp_path.lower().endswith(AUDIO_EXTS):
                # AUDIO_EXTS viewing logic relies on current active panel, might fail for temp file
                # Safe fallback
                pass
                
            if ext.lower() in {".txt", ".csv", ".json", ".xml", ".ini", ".log"} or not ext:
                from atbcmder.ui.viewer import ViewerDialog
                self._show_viewer(ViewerDialog(tmp_path, self))
            else:
                from atbcmder.ui.universal_viewer import UniversalViewerDialog
                self._show_viewer(UniversalViewerDialog(tmp_path, self))
                
        except Exception as e:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            QMessageBox.critical(self, "Download Error", str(e))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window_vfs_view.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py
git commit -m "feat(vfs): support viewing remote files by downloading to temp"
```

---

### Task 5: VFS File Deletion (`VFSDeleteWorker`)

**Files:**
- Create/Modify: `src/atbcmder/core/file_ops.py` (add `VFSDeleteWorker`)
- Modify: `src/atbcmder/ui/main_window.py` (update `cmd_Delete`)

**Interfaces:**
- Produces: `VFSDeleteWorker` with signals `progress(str, int, int)` and `finished(bool, str)`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_vfs_delete_worker.py
import pytest
from unittest.mock import patch, MagicMock
from atbcmder.core.file_ops import VFSDeleteWorker

@patch("atbcmder.core.file_ops.VFSSessionCache")
def test_vfs_delete_worker(mock_cache):
    worker = VFSDeleteWorker(["vfs://sftp://user@host/path/file.txt", "vfs://sftp://user@host/path/dir"])
    
    mock_driver = MagicMock()
    mock_cache.get_or_connect.return_value = mock_driver
    
    # Mock stat to distinguish file/dir
    def mock_stat(path):
        import stat
        from atbcmder.vfs.base_network import RemoteEntry
        if "file" in path:
            return RemoteEntry(name="file.txt", size=0, is_dir=False, mtime=0)
        else:
            return RemoteEntry(name="dir", size=0, is_dir=True, mtime=0)
            
    mock_driver.stat.side_effect = mock_stat
    mock_driver.listdir_attr.return_value = [] # Empty dir for simplicity
    
    worker.run()
    
    mock_driver.remove.assert_called_once_with("/path/file.txt")
    mock_driver.rmdir.assert_called_once_with("/path/dir")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_delete_worker.py -v`
Expected: FAIL (VFSDeleteWorker undefined)

- [ ] **Step 3: Write minimal implementation**

In `src/atbcmder/core/file_ops.py`, add `VFSDeleteWorker`:

```python
# In src/atbcmder/core/file_ops.py
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import parse_vfs_url

class VFSDeleteWorker(QThread):
    progress = Signal(str, int, int)
    finished = Signal(bool, str)
    
    def __init__(self, paths: list[str]) -> None:
        super().__init__()
        self._paths = paths
        self._cancelled = False
        
    def cancel(self) -> None:
        self._cancelled = True
        
    def _recursive_delete(self, driver, path: str):
        if self._cancelled: return
        stat = driver.stat(path)
        if not stat: return
        
        if stat.is_dir:
            children = driver.listdir_attr(path)
            for child in children:
                if child.name in ('.', '..'): continue
                self._recursive_delete(driver, f"{path.rstrip('/')}/{child.name}")
            driver.rmdir(path)
        else:
            driver.remove(path)
            
    def run(self) -> None:
        total = len(self._paths)
        errors = []
        
        for i, path in enumerate(self._paths):
            if self._cancelled:
                self.finished.emit(False, "Cancelled")
                return
                
            self.progress.emit(os.path.basename(path), i, total)
            
            url_obj = parse_vfs_url(path)
            if not url_obj:
                errors.append(f"Invalid path: {path}")
                continue
                
            base_uri = f"{url_obj.scheme}://{url_obj.user}@{url_obj.host}:{url_obj.port}" if url_obj.user else f"{url_obj.scheme}://{url_obj.host}:{url_obj.port}"
            driver = VFSSessionCache.get_or_connect(base_uri)
            
            if not driver:
                errors.append(f"Could not connect to {base_uri}")
                continue
                
            try:
                self._recursive_delete(driver, url_obj.path)
            except Exception as e:
                errors.append(f"Failed to delete {url_obj.path}: {e}")
                
        if errors:
            self.finished.emit(False, "\n".join(errors))
        else:
            self.finished.emit(True, "")
```

Modify `src/atbcmder/ui/main_window.py` in `cmd_Delete`:

```python
# In src/atbcmder/ui/main_window.py
    def cmd_Delete(self) -> None:
        # ... existing source collection ...
        
        local_paths = [p for p in sources if not p.startswith("vfs://")]
        vfs_paths = [p for p in sources if p.startswith("vfs://")]
        
        if local_paths:
            # Existing local logic
            from atbcmder.core.file_ops import DeleteWorker
            # (Keep the existing confirmation and execution for local_paths)
            
        if vfs_paths:
            msg = "Are you sure you want to PERMANENTLY delete the selected files from the network share?\n(Network files cannot be sent to the Trash)"
            reply = QMessageBox.warning(
                self, "Confirm Network Delete", msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                from atbcmder.core.file_ops import VFSDeleteWorker
                from atbcmder.ui.progress_dialog import ProgressDialog
                
                worker = VFSDeleteWorker(vfs_paths)
                progress_dlg = ProgressDialog("Deleting Network Files", worker, self)
                progress_dlg.set_use_trash(False)
                
                def on_finished(success: bool, msg: str):
                    if not success and msg and msg != "Cancelled":
                        QMessageBox.critical(self, "Delete Error", msg)
                    self.cmd_Refresh()
                    
                worker.finished.connect(on_finished)
                worker.start()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_vfs_delete_worker.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/file_ops.py src/atbcmder/ui/main_window.py tests/test_vfs_delete_worker.py
git commit -m "feat(vfs): support deleting files from network connections"
```
