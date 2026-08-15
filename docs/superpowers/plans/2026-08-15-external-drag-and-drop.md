# External Drag & Drop to Third-Party Applications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable dragging files from ATBCmder's main file panels (detail table and thumbnail grid) to external third-party applications (Chrome, VS Code, image editors, Finder, etc.), including seamless extraction of small (<100MB) and user-confirmed large (>=100MB) archive/VFS files to temporary cache.

**Architecture:** A dedicated `DragPayloadHelper` encapsulates drag entry resolution, MIME data construction (`text/uri-list` with `QUrl.fromLocalFile` + `text/plain`), high-DPI drag preview generation with multi-selection count badge, VFS archive/network extraction with size thresholding and lifecycle cache cleanup. `FileSystemModel.flags` and `VfsTableModel.flags` are updated to provide `ItemIsDragEnabled`. `FileTableView` and `ThumbnailView` delegate their `startDrag()` to `DragPayloadHelper`.

**Tech Stack:** Python 3.12+, PySide6 (Qt6 GUI / QDrag / QMimeData / QPainter / QIcon), pytest, fsspec / archive drivers.

## Global Constraints

- **Language & Runtime**: Python 3.12+ with type hints everywhere (`-> None`, `-> list[str]`, etc.).
- **GUI Toolkit**: PySide6 (Qt6).
- **Architecture Compliance**: Adhere strictly to Fusion style, macOS menu/dock compatibility, and `src/atbcmder/` layout.
- **i18n Mandatory**: All user-visible strings must be wrapped in `tr(...)`.
- **Testing**: pytest with `PYTHONPATH=src`.

---

### Task 1: Core Drag Payload Helper (`src/atbcmder/ui/drag_helper.py`)

**Files:**
- Create: `src/atbcmder/ui/drag_helper.py`
- Test: `tests/test_drag_helper.py`

**Interfaces:**
- Produces:
  - `DragPayloadHelper.resolve_drag_entries(view: QAbstractItemView) -> list[FileEntry]`
  - `DragPayloadHelper.create_mime_data(paths: list[str]) -> QMimeData`
  - `DragPayloadHelper.create_drag_pixmap(paths: list[str], view: QWidget) -> tuple[QPixmap, QPoint]`
  - `DragPayloadHelper.get_cache_root() -> str`
  - `DragPayloadHelper.cleanup_cache() -> None`
  - `DragPayloadHelper.extract_vfs_file(vfs_path: str, cache_dir: str) -> str | None`
  - `DragPayloadHelper.resolve_local_paths(entries: list[FileEntry], parent_widget: QWidget | None = None) -> list[str]`
  - `DragPayloadHelper.start_drag(view: QAbstractItemView, supported_actions: Qt.DropAction) -> Qt.DropAction`

- [ ] **Step 1: Write the failing tests in `tests/test_drag_helper.py`**

```python
import os
import shutil
import tempfile
import zipfile
import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QApplication, QTableView, QMessageBox

from atbcmder.core.fs_model import FileEntry
from atbcmder.ui.drag_helper import DragPayloadHelper


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_create_mime_data(qapp, tmp_path):
    file1 = tmp_path / "test1.txt"
    file1.write_text("hello")
    file2 = tmp_path / "test2.png"
    file2.write_bytes(b"\x89PNG")

    paths = [str(file1), str(file2)]
    mime = DragPayloadHelper.create_mime_data(paths)

    assert mime.hasUrls()
    urls = mime.urls()
    assert len(urls) == 2
    assert urls[0].toLocalFile() == str(file1)
    assert urls[1].toLocalFile() == str(file2)
    assert mime.hasText()
    assert str(file1) in mime.text()
    assert str(file2) in mime.text()


def test_resolve_local_paths_with_local_files(qapp, tmp_path):
    file1 = tmp_path / "local1.txt"
    file1.write_text("abc")
    e1 = FileEntry.from_path(str(file1))
    
    paths = DragPayloadHelper.resolve_local_paths([e1])
    assert paths == [str(file1)]


def test_resolve_local_paths_with_small_vfs_archive(qapp, tmp_path):
    # Create a test zip file
    zip_path = tmp_path / "sample.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("inner_doc.txt", "inside zip content")

    vfs_path = f"vfs://{zip_path}/inner_doc.txt"
    entry = FileEntry.virtual(
        name="inner_doc.txt",
        is_dir=False,
        size=18,
        mtime=0.0,
        path=vfs_path,
    )

    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert len(paths) == 1
    assert os.path.exists(paths[0])
    with open(paths[0], "r", encoding="utf-8") as f:
        assert f.read() == "inside zip content"


def test_resolve_local_paths_large_vfs_confirmation_cancel(qapp, tmp_path, monkeypatch):
    # Create large entry
    zip_path = tmp_path / "large.zip"
    vfs_path = f"vfs://{zip_path}/large.bin"
    entry = FileEntry.virtual(
        name="large.bin",
        is_dir=False,
        size=120 * 1024 * 1024,  # 120MB
        mtime=0.0,
        path=vfs_path,
    )

    # Mock QMessageBox.question to return No/Cancel
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No)

    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert paths == []


def test_drag_pixmap_creation(qapp, tmp_path):
    file1 = tmp_path / "test.txt"
    file1.write_text("hi")
    view = QTableView()

    pixmap, hot_spot = DragPayloadHelper.create_drag_pixmap([str(file1)], view)
    assert not pixmap.isNull()
    assert hot_spot.x() >= 0 and hot_spot.y() >= 0

    # Multi-file badge
    pixmap_multi, _ = DragPayloadHelper.create_drag_pixmap([str(file1), str(tmp_path)], view)
    assert not pixmap_multi.isNull()


def test_cache_cleanup(qapp):
    cache_root = DragPayloadHelper.get_cache_root()
    os.makedirs(cache_root, exist_ok=True)
    test_sub = os.path.join(cache_root, "test_session")
    os.makedirs(test_sub, exist_ok=True)
    with open(os.path.join(test_sub, "temp.txt"), "w") as f:
        f.write("test")

    assert os.path.exists(cache_root)
    DragPayloadHelper.cleanup_cache()
    assert not os.path.exists(cache_root) or len(os.listdir(cache_root)) == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_drag_helper.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.ui.drag_helper'`

- [ ] **Step 3: Implement `src/atbcmder/ui/drag_helper.py`**

```python
"""
DragPayloadHelper: Centralized helper for preparing and initiating Drag & Drop payloads.
Supports local files and VFS archive/remote files (<100MB auto-extracted, >=100MB confirmed).
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import uuid
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, Qt, QUrl, QMimeData
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QAbstractItemView, QMessageBox, QStyle, QWidget

from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileEntry
from atbcmder.core.i18n import tr

logger = logging.getLogger(__name__)


class DragPayloadHelper:
    CACHE_DIR_NAME = "atbcmder_drag_cache"
    LARGE_FILE_THRESHOLD_BYTES = 100 * 1024 * 1024  # 100 MB

    @classmethod
    def get_cache_root(cls) -> str:
        """Return the root path for drag-and-drop extracted files."""
        return os.path.join(tempfile.gettempdir(), cls.CACHE_DIR_NAME)

    @classmethod
    def cleanup_cache(cls) -> None:
        """Clean up the entire temporary drag cache directory."""
        cache_root = cls.get_cache_root()
        if os.path.exists(cache_root):
            try:
                shutil.rmtree(cache_root, ignore_errors=True)
            except Exception as e:
                logger.warning("Failed to cleanup drag cache root: %s", e)

    @classmethod
    def resolve_drag_entries(cls, view: QAbstractItemView) -> list[FileEntry]:
        """Resolve the list of FileEntry objects to drag from the view."""
        model = view.model()
        if not model:
            return []

        # Check if model has selected_entries
        entries: list[FileEntry] = []
        if hasattr(model, "selected_entries"):
            entries = [e for e in model.selected_entries() if e.name != ".."]

        # If no selected entries, fall back to current item under cursor
        if not entries:
            idx = view.currentIndex()
            if idx.isValid() and hasattr(model, "entry_at"):
                entry = model.entry_at(idx.row())
                if entry and entry.name != "..":
                    entries = [entry]

        return entries

    @classmethod
    def extract_vfs_file(cls, vfs_path: str, session_dir: str) -> str | None:
        """Extract or download a VFS file to a session cache directory."""
        os.makedirs(session_dir, exist_ok=True)
        
        # Check archive VFS: vfs:///path/to/archive.ext/inner/path
        if vfs_path.startswith("vfs://") and not ("://" in vfs_path[6:]):
            path_without_scheme = vfs_path[6:]
            parts = path_without_scheme.split("/")
            archive_path = ""
            internal_path = ""
            for i in range(1, len(parts)):
                candidate = "/".join(parts[:i])
                if os.path.isfile(candidate):
                    archive_path = candidate
                    internal_path = "/".join(parts[i:])
                    break

            if archive_path and internal_path:
                try:
                    from atbcmder.core.archive_drivers import get_driver
                    driver_cls = get_driver(archive_path)
                    driver = driver_cls(archive_path, "r")
                    members = driver.get_members()
                    target_member = None
                    for m in members:
                        if m.name.rstrip("/") == internal_path.rstrip("/"):
                            target_member = m
                            break
                    if target_member:
                        driver.extract_member(target_member, session_dir)
                        driver.close()
                        dest_file = os.path.join(session_dir, os.path.basename(internal_path))
                        if os.path.exists(dest_file):
                            return dest_file
                    driver.close()
                except Exception as ex:
                    logger.error("Failed to extract archive member %s: %s", vfs_path, ex)

        # Fallback to VFSManager / network VFS
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            from atbcmder.core.stream_copy_worker import stream_copy_file
            vm = VFSManager.get_instance()
            fs, clean_path = vm.get_fs(vfs_path)
            basename = os.path.basename(clean_path.rstrip("/")) or "downloaded_file"
            dest_file = os.path.join(session_dir, basename)
            stream_copy_file(fs, clean_path, vm._local_fs, dest_file)
            if os.path.exists(dest_file):
                return dest_file
        except Exception as ex:
            logger.error("VFSManager extraction failed for %s: %s", vfs_path, ex)

        return None

    @classmethod
    def resolve_local_paths(
        cls,
        entries: list[FileEntry],
        parent_widget: QWidget | None = None,
    ) -> list[str]:
        """Convert a list of FileEntries to local filesystem paths.
        Extracts VFS entries to a temp directory, prompting if total size >= 100MB."""
        local_paths: list[str] = []
        vfs_entries: list[FileEntry] = []
        vfs_total_size: int = 0

        for entry in entries:
            if not entry.path.startswith("vfs://"):
                local_paths.append(entry.path)
            else:
                vfs_entries.append(entry)
                vfs_total_size += max(0, entry.size)

        if not vfs_entries:
            return local_paths

        # Large VFS file confirmation
        if vfs_total_size >= cls.LARGE_FILE_THRESHOLD_BYTES:
            size_mb = vfs_total_size / (1024 * 1024)
            count = len(vfs_entries)
            title = tr("Extract Files for Drag & Drop")
            msg = (
                tr(
                    "The selected %d virtual file(s) total %.1f MB.\n"
                    "Dragging to an external application requires extracting them to a temporary folder first.\n\n"
                    "Do you want to extract and continue?"
                )
                % (count, size_mb)
            )
            res = QMessageBox.question(
                parent_widget,
                title,
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if res != QMessageBox.StandardButton.Yes:
                return []

        session_id = str(uuid.uuid4())[:8]
        session_dir = os.path.join(cls.get_cache_root(), session_id)

        for entry in vfs_entries:
            extracted_path = cls.extract_vfs_file(entry.path, session_dir)
            if extracted_path and os.path.exists(extracted_path):
                local_paths.append(extracted_path)

        return local_paths

    @classmethod
    def create_mime_data(cls, paths: list[str]) -> QMimeData:
        """Create QMimeData with text/uri-list and text/plain formats."""
        mime_data = QMimeData()
        urls = [QUrl.fromLocalFile(p) for p in paths]
        mime_data.setUrls(urls)
        mime_data.setText("\n".join(paths))
        return mime_data

    @classmethod
    def create_drag_pixmap(cls, paths: list[str], view: QWidget) -> tuple[QPixmap, QPoint]:
        """Generate high-DPI drag preview pixmap with count badge for multi-file drags."""
        count = len(paths)
        pixmap = None

        if count == 1:
            try:
                cfg = Config()
                if hasattr(cfg, "clipboard_service") and cfg.clipboard_service and cfg.clipboard_service.finder:
                    pixmap = cfg.clipboard_service.finder.get_file_icon_pixmap(paths[0], 32)
            except Exception:
                pixmap = None

        if not pixmap or pixmap.isNull():
            pixmap = view.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon).pixmap(32, 32)

        if count > 1:
            dpr = view.devicePixelRatioF() if hasattr(view, "devicePixelRatioF") else 1.0
            base_w, base_h = 44, 40
            badge_pixmap = QPixmap(int(base_w * dpr), int(base_h * dpr))
            badge_pixmap.setDevicePixelRatio(dpr)
            badge_pixmap.fill(Qt.GlobalColor.transparent)

            painter = QPainter(badge_pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            # Draw base file icon
            if pixmap and not pixmap.isNull():
                painter.drawPixmap(0, 4, 32, 32, pixmap)

            # Draw count badge
            text = str(count) if count < 100 else "99+"
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(11)
            painter.setFont(font)

            badge_w = max(18, 10 + len(text) * 7)
            badge_h = 16
            badge_x = base_w - badge_w
            badge_y = 0

            path = QPainterPath()
            path.addRoundedRect(badge_x, badge_y, badge_w, badge_h, badge_h / 2, badge_h / 2)
            painter.fillPath(path, QColor(0, 122, 255, 230))  # macOS blue badge

            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(
                int(badge_x), int(badge_y), int(badge_w), int(badge_h),
                int(Qt.AlignmentFlag.AlignCenter),
                text,
            )
            painter.end()
            pixmap = badge_pixmap
            hot_spot = QPoint(16, 20)
        else:
            hot_spot = QPoint(pixmap.width() // 2, pixmap.height() // 2)

        return pixmap, hot_spot

    @classmethod
    def start_drag(
        cls,
        view: QAbstractItemView,
        supported_actions: Qt.DropAction = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
    ) -> Qt.DropAction:
        """Main entry point to initiate a drag operation from a view."""
        entries = cls.resolve_drag_entries(view)
        if not entries:
            return Qt.DropAction.IgnoreAction

        paths = cls.resolve_local_paths(entries, parent_widget=view.window())
        if not paths:
            return Qt.DropAction.IgnoreAction

        mime_data = cls.create_mime_data(paths)
        drag = QDrag(view)
        drag.setMimeData(mime_data)

        pixmap, hot_spot = cls.create_drag_pixmap(paths, view)
        if pixmap and not pixmap.isNull():
            drag.setPixmap(pixmap)
            drag.setHotSpot(hot_spot)

        default_action = Qt.DropAction.CopyAction
        return drag.exec(supported_actions, default_action)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_drag_helper.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/drag_helper.py tests/test_drag_helper.py
git commit -m "feat: add DragPayloadHelper for unified drag and drop to external apps"
```

---

### Task 2: Enable Drag Flags in File Models

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:1028-1038`
- Modify: `src/atbcmder/core/vfs_table_model.py:170-190`
- Test: `tests/test_drag_helper.py`

**Interfaces:**
- Consumes: `QAbstractTableModel.flags(index: QModelIndex) -> Qt.ItemFlag`
- Produces: `flags(index)` includes `Qt.ItemFlag.ItemIsDragEnabled` for valid non-`".."` entries.

- [ ] **Step 1: Write the failing tests in `tests/test_drag_helper.py`**

Append to `tests/test_drag_helper.py`:
```python
def test_fs_model_flags_drag_enabled(qapp, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    model = FileSystemModel()
    test_dir = tmp_path / "flag_test"
    test_dir.mkdir()
    (test_dir / "file1.txt").write_text("abc")
    
    model.navigate_to(str(test_dir), push_history=False)
    
    # Check flags for items
    for row in range(model.rowCount()):
        entry = model.entry_at(row)
        idx = model.index(row, 0)
        flags = model.flags(idx)
        if entry.name == "..":
            assert not (flags & Qt.ItemFlag.ItemIsDragEnabled)
        else:
            assert bool(flags & Qt.ItemFlag.ItemIsDragEnabled)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_drag_helper.py -k test_fs_model_flags_drag_enabled -v`
Expected: FAIL (because `ItemIsDragEnabled` is not currently set in `flags`)

- [ ] **Step 3: Update `flags()` in `src/atbcmder/core/fs_model.py` and `src/atbcmder/core/vfs_table_model.py`**

In `src/atbcmder/core/fs_model.py`:
```python
    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        default_flags = super().flags(index)
        if not index.isValid():
            return default_flags
        row, col = index.row(), index.column()
        if row < len(self._entries):
            entry = self._entries[row]
            if entry.name != "..":
                default_flags |= Qt.ItemFlag.ItemIsDragEnabled
            if col == COL_IDX.get("name", 0) and entry.name != "..":
                default_flags |= Qt.ItemFlag.ItemIsEditable
        return default_flags
```

In `src/atbcmder/core/vfs_table_model.py`:
```python
    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        default_flags = super().flags(index)
        if not index.isValid():
            return default_flags
        row = index.row()
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            if entry.name != "..":
                default_flags |= Qt.ItemFlag.ItemIsDragEnabled
        return default_flags
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_drag_helper.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py src/atbcmder/core/vfs_table_model.py tests/test_drag_helper.py
git commit -m "feat: add ItemIsDragEnabled to FileSystemModel and VfsTableModel flags"
```

---

### Task 3: View Integration and Lifecycle Cache Cleanup

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:635-679`
- Modify: `src/atbcmder/ui/thumbnail_view.py:276-298`
- Modify: `src/atbcmder/main.py`
- Test: `tests/test_drag_helper.py`

**Interfaces:**
- Consumes: `DragPayloadHelper.start_drag(view, supported_actions)`
- Consumes: `DragPayloadHelper.cleanup_cache()`

- [ ] **Step 1: Update `startDrag` in `FileTableView` (`src/atbcmder/ui/file_panel.py`)**

Replace lines 635-679 with:
```python
    def startDrag(self, supportedActions: Qt.DropAction) -> None:
        from atbcmder.ui.drag_helper import DragPayloadHelper
        DragPayloadHelper.start_drag(self, supportedActions)
```

- [ ] **Step 2: Update `startDrag` in `ThumbnailView` (`src/atbcmder/ui/thumbnail_view.py`)**

Replace lines 276-298 with:
```python
    def startDrag(self, supportedActions: Qt.DropAction) -> None:
        from atbcmder.ui.drag_helper import DragPayloadHelper
        DragPayloadHelper.start_drag(self, supportedActions)
```

- [ ] **Step 3: Register cache cleanup on startup and shutdown in `src/atbcmder/main.py`**

In `src/atbcmder/main.py`:
```python
import atexit
from atbcmder.ui.drag_helper import DragPayloadHelper

# On startup: clean any leftover temp drag cache
DragPayloadHelper.cleanup_cache()

# On shutdown: register cleanup
atexit.register(DragPayloadHelper.cleanup_cache)
app.aboutToQuit.connect(DragPayloadHelper.cleanup_cache)
```

- [ ] **Step 4: Run all unit and integration tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_drag_helper.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/file_panel.py src/atbcmder/ui/thumbnail_view.py src/atbcmder/main.py
git commit -m "feat: integrate DragPayloadHelper into FileTableView, ThumbnailView, and main app"
```

---

### Task 4: Full Regression and Verification

**Files:**
- Test: `tests/` (entire suite)

- [ ] **Step 1: Run complete test suite**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests PASS

- [ ] **Step 2: Verify application launch and manual drag-and-drop**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`
Verify:
1. Drag a file from FileTableView to external text editor or Chrome upload area.
2. Drag multiple files to Finder or desktop.
3. Switch to ThumbnailView and drag items to external apps.
