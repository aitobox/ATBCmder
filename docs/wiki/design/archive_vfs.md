<!-- Source: docs/superpowers/plans/2026-07-07-archive-vfs.md -->

# Archive Virtual File System (VFS) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Treat archive files (`.zip`, `.tar`, `.7z`) as Virtual File Systems allowing users to navigate and operate on internal files natively within the file panels.

**Architecture:** Extend `FileSystemModel` to support `vfs://` schema paths. Extract files to `/tmp` for viewing. Implement a `RepackWorker` to handle modification of read-only formats by safely extracting, modifying, and recompressing archives, guarded by a configurable size warning.

**Tech Stack:** Python 3.12, PySide6, standard library `zipfile`, `tarfile`, third-party `py7zr`.

## Global Constraints

- Target macOS native patterns, PySide6, Python 3.12+.
- Use `try...finally` for resource cleanup.
- Handle paths securely to prevent path traversal in archives.
- YAGNI and TDD strictly applied.

---

### Task 1: VFS State and Model Loading (Read-Only Listing)

**Files:**
- Modify: `src/atbcmder/core/fs_model.py`
- Test: `tests/test_archive_vfs_model.py`

**Interfaces:**
- Consumes: `ArchiveDriver.get_members(archive_path)`
- Produces: `FileSystemModel.navigate_to` supporting `vfs://` schema.

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
from atbcmder.core.fs_model import FileSystemModel

def test_vfs_path_parsing_and_loading(qtbot, tmp_path):
    import zipfile
    archive_path = tmp_path / "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("folder1/", "")
        zf.writestr("folder1/file.txt", "content")
        
    model = FileSystemModel()
    vfs_path = f"vfs://{archive_path}/"
    model.navigate_to(vfs_path)
    
    # Wait for loader
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    
    entries = model.entries
    assert len(entries) > 0
    # Should contain ".." and "folder1"
    names = [e.name for e in entries]
    assert ".." in names
    assert "folder1" in names
    
    # Navigate deeper
    model.navigate_to(f"vfs://{archive_path}/folder1/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    names = [e.name for e in model.entries]
    assert "file.txt" in names
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_vfs_model.py::test_vfs_path_parsing_and_loading -v`
Expected: FAIL due to path not found or invalid vfs parsing.

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/core/fs_model.py`:
- In `_load_directory`, detect `vfs://` prefix.
- Parse `vfs://[archive_path]/[internal_path]`.
- Fetch all members via `get_archive_driver(archive_path).get_members()`.
- Filter members that belong to `[internal_path]` directly (one level deep) to create virtual `FileEntry` objects. Include a `..` entry if `internal_path` is not `/`.

```python
# In src/atbcmder/core/fs_model.py, update DirLoaderWorker
    def run(self) -> None:
        if self.path.startswith("vfs://"):
            self._load_vfs()
            return
        # existing standard fs load...

    def _load_vfs(self):
        from atbcmder.core.archive_drivers import get_archive_driver
        path_without_scheme = self.path[6:]
        # Extract archive_path and internal_path (e.g. by finding first valid file part)
        # For simplicity, assume path matches an existing file in the prefix.
        import os
        parts = path_without_scheme.split('/')
        archive_path = ""
        internal_path = ""
        for i in range(1, len(parts)):
            candidate = '/'.join(parts[:i])
            if os.path.isfile(candidate):
                archive_path = candidate
                internal_path = '/'.join(parts[i:])
                break
        
        if not archive_path:
            self.error.emit(f"Invalid VFS path: {self.path}", self.path)
            return

        try:
            driver = get_archive_driver(archive_path)
            members = driver.get_members()
            entries = []
            
            # Add parent dir ".." if not at root
            if internal_path.strip('/'):
                entries.append(FileEntry(display_name=".."))
                
            # Filter members for current internal path
            prefix = internal_path.lstrip('/')
            if prefix and not prefix.endswith('/'):
                prefix += '/'
                
            seen_names = set()
            for m in members:
                if m.filename.startswith(prefix) and m.filename != prefix:
                    rel_name = m.filename[len(prefix):]
                    name_parts = rel_name.split('/')
                    child_name = name_parts[0]
                    is_dir = len(name_parts) > 1 or m.is_dir
                    
                    if child_name not in seen_names and child_name:
                        seen_names.add(child_name)
                        entry = FileEntry(display_name=child_name)
                        entry.size = 0 if is_dir else m.file_size
                        entry.mtime = m.mtime
                        entry._is_dir = is_dir
                        entries.append(entry)
                        
            self.loaded.emit(entries, self.path)
        except Exception as e:
            self.error.emit(str(e), self.path)
```
*(Ensure `FileEntry` constructor allows manual field setting or overriding without real `os.DirEntry`)*

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_vfs_model.py::test_vfs_path_parsing_and_loading -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_archive_vfs_model.py
git commit -m "feat(vfs): add read-only virtual file system listing in FileSystemModel"
```

---

### Task 2: VFS Navigation (Enter/Exit Archive)

**Files:**
- Modify: `src/atbcmder/ui/main_window.py` (or `src/atbcmder/ui/file_panel.py`)
- Test: `tests/test_archive_vfs_navigation.py`

**Interfaces:**
- Consumes: `FileTableView` key events and Enter handling.
- Produces: Seamless switching in/out of VFS.

- [ ] **Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow
from PySide6.QtCore import Qt

def test_vfs_navigation_enter_exit(qtbot, tmp_path):
    import zipfile
    archive_path = tmp_path / "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("folder1/", "")
    
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    panel = window.left_panel
    model = panel.current_model()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    
    idx = model.index_of_name("test.zip")
    panel.current_view().setCurrentIndex(model.index(idx, 0))
    
    # Trigger enter
    qtbot.keyClick(panel.current_view(), Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: model.current_path.startswith("vfs://"), timeout=5000)
    assert model.current_path == f"vfs://{archive_path}/"
    
    # Exit VFS via ".."
    idx = model.index_of_name("..")
    panel.current_view().setCurrentIndex(model.index(idx, 0))
    qtbot.keyClick(panel.current_view(), Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not model.current_path.startswith("vfs://"), timeout=5000)
    assert model.current_path == str(tmp_path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_vfs_navigation.py -v`
Expected: FAIL, Enter on zip opens `ArchiveDialog` instead of navigating.

- [ ] **Step 3: Write minimal implementation**

Modify `cmd_OpenArchive` or `_on_file_activated` logic to navigate instead of popping up the dialog.
Modify `navigate_parent()` in `fs_model.py` to handle exiting VFS if at VFS root.

```python
# In src/atbcmder/core/fs_model.py, update navigate_parent
    def navigate_parent(self) -> None:
        if self.current_path.startswith("vfs://"):
            path_without_scheme = self.current_path[6:]
            import os
            parts = path_without_scheme.split('/')
            archive_path = ""
            for i in range(1, len(parts)):
                if os.path.isfile('/'.join(parts[:i])):
                    archive_path = '/'.join(parts[:i])
                    internal_path = '/'.join(parts[i:])
                    break
            if internal_path in ('', '/'):
                self.navigate_to(os.path.dirname(archive_path))
            else:
                parent_internal = os.path.dirname(internal_path.rstrip('/'))
                self.navigate_to(f"vfs://{archive_path}/{parent_internal}/")
        else:
            # original implementation...
```
*(In `MainWindow` or `FilePanel` logic, instead of opening `ArchiveDialog` directly on Enter for archives, call `model.navigate_to(f"vfs://{filepath}/")`)*

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_vfs_navigation.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py src/atbcmder/ui/main_window.py tests/test_archive_vfs_navigation.py
git commit -m "feat(vfs): seamless Enter navigation into and out of archive VFS"
```

---

### Task 3: Viewing / Executing Internal Files

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_archive_vfs_viewing.py`

**Interfaces:**
- Consumes: Enter key on a non-directory virtual file.
- Produces: Temporary extraction and `QDesktopServices.openUrl`.

- [ ] **Step 1: Write the failing test**

```python
def test_vfs_view_file(qtbot, tmp_path, monkeypatch):
    import zipfile
    from atbcmder.ui.main_window import MainWindow
    from PySide6.QtCore import Qt
    
    archive_path = tmp_path / "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("file.txt", "hello")
        
    window = MainWindow()
    qtbot.addWidget(window)
    
    opened_urls = []
    import PySide6.QtGui
    monkeypatch.setattr(PySide6.QtGui.QDesktopServices, "openUrl", lambda url: opened_urls.append(url))
    
    model = window.left_panel.current_model()
    model.navigate_to(f"vfs://{archive_path}/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    
    idx = model.index_of_name("file.txt")
    window.left_panel.current_view().setCurrentIndex(model.index(idx, 0))
    qtbot.keyClick(window.left_panel.current_view(), Qt.Key.Key_Return)
    
    qtbot.waitUntil(lambda: len(opened_urls) > 0, timeout=5000)
    assert opened_urls[0].toLocalFile().endswith("file.txt")
    assert "hello" in open(opened_urls[0].toLocalFile()).read()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_vfs_viewing.py -v`

- [ ] **Step 3: Write minimal implementation**

In `MainWindow.cmd_View` or the file activation handler:
```python
        if model.current_path.startswith("vfs://") and not entry.is_dir():
            # Extract to temp
            import tempfile, os, shutil
            from atbcmder.core.archive_drivers import get_archive_driver
            
            temp_dir = tempfile.mkdtemp(prefix="dc_vfs_")
            archive_path = model.current_path[6:].split('.zip/')[0] + '.zip' # naive split, needs robust parser
            internal_path = model.current_path[6+len(archive_path)+1:] + entry.name
            
            driver = get_archive_driver(archive_path)
            driver.extract_members([internal_path], temp_dir)
            
            temp_file = os.path.join(temp_dir, internal_path)
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl.fromLocalFile(temp_file))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_vfs_viewing.py -v`

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_archive_vfs_viewing.py
git commit -m "feat(vfs): extract and open files from within VFS to temp directory"
```

---

### Task 4: Archive Modification (Delete) with RepackWorker

**Files:**
- Create: `src/atbcmder/core/repack_worker.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_archive_repack_worker.py`

**Interfaces:**
- Consumes: VFS Delete command.
- Produces: `RepackWorker` that handles safely modifying the archive.

- [ ] **Step 1: Write the failing test**

```python
def test_repack_worker_delete():
    import zipfile, os
    from PySide6.QtCore import QEventLoop
    from atbcmder.core.repack_worker import RepackWorker
    
    archive_path = "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("keep.txt", "keep")
        zf.writestr("delete.txt", "delete")
        
    worker = RepackWorker(archive_path, deletes=["delete.txt"], adds=[])
    loop = QEventLoop()
    worker.finished.connect(loop.quit)
    worker.start()
    loop.exec()
    
    with zipfile.ZipFile(archive_path, 'r') as zf:
        names = zf.namelist()
        assert "keep.txt" in names
        assert "delete.txt" not in names
    os.remove(archive_path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_repack_worker.py -v`

- [ ] **Step 3: Write minimal implementation**

Create `src/atbcmder/core/repack_worker.py`:
```python
import os, tempfile, shutil
from PySide6.QtCore import QThread, Signal
from atbcmder.core.archive_drivers import get_archive_driver

class RepackWorker(QThread):
    finished = Signal(bool, str) # success, error_msg

    def __init__(self, archive_path: str, deletes: list[str], adds: list[tuple[str, str]]):
        super().__init__()
        self.archive_path = archive_path
        self.deletes = deletes
        self.adds = adds # list of (src_physical, dst_internal)

    def run(self):
        temp_dir = tempfile.mkdtemp(prefix="dc_repack_")
        try:
            driver = get_archive_driver(self.archive_path)
            driver.extract_members([m.filename for m in driver.get_members()], temp_dir)
            
            for del_path in self.deletes:
                target = os.path.join(temp_dir, del_path)
                if os.path.exists(target):
                    if os.path.isdir(target): shutil.rmtree(target)
                    else: os.remove(target)
                    
            for src, dst in self.adds:
                target = os.path.join(temp_dir, dst)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.isdir(src): shutil.copytree(src, target, dirs_exist_ok=True)
                else: shutil.copy2(src, target)
                
            temp_archive = self.archive_path + ".tmp"
            from atbcmder.core.archive_workers import PackWorker
            # Sync pack for repack:
            if self.archive_path.endswith('.zip'):
                import zipfile
                with zipfile.ZipFile(temp_archive, 'w') as zf:
                    for root, _, files in os.walk(temp_dir):
                        for f in files:
                            abs_path = os.path.join(root, f)
                            rel_path = os.path.relpath(abs_path, temp_dir)
                            zf.write(abs_path, rel_path)
            
            os.replace(temp_archive, self.archive_path)
            self.finished.emit(True, "")
        except Exception as e:
            self.finished.emit(False, str(e))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
```
*(Also implement the config check `<ArchiveRepackWarningMB>` threshold in MainWindow before starting `RepackWorker` for VFS deletes.)*

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBCmder pytest tests/test_archive_repack_worker.py -v`

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/repack_worker.py tests/test_archive_repack_worker.py
git commit -m "feat(vfs): implement RepackWorker for in-place archive modifications"
```


---

<!-- Source: docs/superpowers/specs/2026-07-07-archive-vfs-design.md -->

# Archive Virtual File System (VFS) Design Specification

## Overview
This feature extends the file panels to treat archive files (`.zip`, `.tar`, `.tar.gz`, `.7z`) as Virtual File Systems (VFS). Users can navigate into an archive file just like a normal directory and perform standard file operations (View, Copy, Move, Delete) on the files inside.

## 1. VFS Path and State Design
- **Path Schema:** The system will use a `vfs://` schema prefix to distinguish archive browsing from physical filesystem browsing. 
  - Format: `vfs://[physical_archive_path]/[internal_archive_path]`
  - Example: `vfs:///Users/brainzhang/test.zip/inner_folder/`
- **Model Modifications:** `FileSystemModel` will parse the `current_path`. If it starts with `vfs://`, it will:
  1. Extract the physical archive path and the internal directory path.
  2. Use `ArchiveDriver.get_members()` to fetch the flat list of all members.
  3. Filter and group the flat list to generate a virtual directory tree for the requested internal path.
  4. Populate the `FileEntry` objects with the virtual metadata (size, time, type).
- **Navigation:**
  - Pressing `Enter` on an archive file switches the panel into VFS mode by updating `current_path` to the `vfs://` format.
  - Pressing `Enter` on a `..` entry at the VFS root (`/`) exits VFS mode and returns to the physical directory, selecting the archive file.

## 2. Viewing and Executing Internal Files
- **Action:** When a user presses `Enter` on a file *inside* the VFS.
- **Mechanism:**
  - The file is extracted to a temporary folder (`/tmp/doublecmd_vfs_temp/`).
  - The system calls `QDesktopServices.openUrl(QUrl.fromLocalFile(temp_path))` to open it with the default macOS application.

## 3. Copying / Extracting Out
- **Action:** Copying or moving files/folders from a VFS panel to a physical panel.
- **Mechanism:**
  - This translates directly to an extraction operation.
  - Uses the existing `ExtractWorker`. The source paths will be the internal VFS paths, and the destination will be the physical panel's `current_path`.

## 4. Modifying the Archive (Delete, Copy-In) & Repack Engine
- **Action:** Deleting a file inside the VFS, or pasting a physical file into the VFS.
- **Physical Constraints:** Formats like `.tar` and `.7z` do not support efficient random-access deletion or appending.
- **Repack Engine (`RepackWorker`):**
  To support modifications across all archive formats universally, a `RepackWorker` will be implemented:
  1. Extract the entire archive to a secure temporary directory.
  2. Apply the requested modifications (delete target files, or copy in new files).
  3. Re-compress the temporary directory into a new archive file.
  4. Replace the original archive file with the new one.
- **Large File Warning (User Configuration):**
  - Repacking large archives is computationally expensive.
  - A new configuration key will be added to `atbcmder.xml`: `<ArchiveRepackWarningMB>100</ArchiveRepackWarningMB>`.
  - Before triggering `RepackWorker`, the size of the physical archive is checked.
  - If `size > ArchiveRepackWarningMB * 1024 * 1024`, a `QMessageBox` is shown: "Modifying this archive requires re-packing the entire file, which may take a long time. Do you wish to continue?"
  - Only proceed if the user clicks "Yes".

## 5. Security & Error Handling
- **Path Traversal:** Ensure all VFS paths are strictly sanitized to prevent `../` attacks escaping the virtual root.
- **Disk Space:** Check if sufficient disk space is available in `/tmp` before extracting large archives for repacking.
- **Atomicity:** When repacking, compress to a temporary file first, then use `os.replace()` to overwrite the original archive to prevent data corruption if the process is interrupted.


---

