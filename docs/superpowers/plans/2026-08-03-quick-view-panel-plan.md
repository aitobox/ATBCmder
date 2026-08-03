# Quick View Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the Quick View Panel feature (`cm_QuickView`, triggered via `Ctrl+Q`), allowing users to preview files or view file metadata/permissions in the opposite panel with live selection updates and symmetric panel flipping.

**Architecture:** Create `QuickViewContainer` and `QuickViewPropertiesWidget` in `src/atbcmder/ui/quick_view_panel.py`. Embed `QuickViewContainer` inside `FilePanel`'s central stacked widget. Wire `MainWindow` to handle `cm_QuickView`, track active panel selection changes, and perform symmetric flips on tab/focus switch.

**Tech Stack:** Python 3.12, PySide6 (Qt6), pytest.

## Global Constraints

- Python 3.12+ with type hints everywhere (`-> None`, `def foo(x: int) -> str:`).
- GUI built using PySide6.
- All user-facing strings must use `tr(...)` from `atbcmder.core.i18n`.
- Run tests with `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`.

---

### Task 1: Quick View Widgets (`QuickViewPropertiesWidget` & `QuickViewContainer`)

**Files:**
- Create: `src/atbcmder/ui/quick_view_panel.py`
- Create: `tests/test_quick_view.py`

**Interfaces:**
- Produces:
  - `QuickViewPropertiesWidget(QWidget)`:
    - `__init__(parent=None)`
    - `load_file(filepath: str, entry: FileEntry | None = None) -> None`
    - `retranslate_ui() -> None`
  - `QuickViewContainer(QWidget)`:
    - `__init__(parent=None)`
    - `load_file(filepath: str, entry: FileEntry | None = None) -> None`
    - `clear() -> None`
    - `cleanup() -> None`

- [ ] **Step 1: Write failing unit tests for QuickViewContainer & QuickViewPropertiesWidget**

```python
# tests/test_quick_view.py
import pytest
from PySide6.QtWidgets import QApplication
import os
import tempfile

from atbcmder.ui.quick_view_panel import QuickViewContainer, QuickViewPropertiesWidget
from atbcmder.core.fs_model import FileEntry

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app

def test_quick_view_properties_widget_load_file(qapp, tmp_path):
    test_file = tmp_path / "sample.txt"
    test_file.write_text("hello world")
    
    widget = QuickViewPropertiesWidget()
    widget.load_file(str(test_file))
    assert widget.filepath == str(test_file)
    assert widget.lbl_full_path_val.text() == str(test_file)

def test_quick_view_container_load_text_file(qapp, tmp_path):
    test_file = tmp_path / "test.py"
    test_file.write_text("print('hello')")
    
    container = QuickViewContainer()
    container.load_file(str(test_file))
    assert container.current_filepath == str(test_file)
    container.cleanup()

def test_quick_view_container_fallback_properties(qapp, tmp_path):
    test_dir = tmp_path / "folder"
    test_dir.mkdir()
    
    container = QuickViewContainer()
    container.load_file(str(test_dir))
    assert container.current_filepath == str(test_dir)
    assert container.stack.currentIndex() == 1  # Properties view index
    container.cleanup()
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_quick_view.py -v`
Expected: FAIL (ModuleNotFoundError: No module named 'atbcmder.ui.quick_view_panel')

- [ ] **Step 3: Implement QuickViewPropertiesWidget & QuickViewContainer**

```python
# src/atbcmder/ui/quick_view_panel.py
"""
Quick View Panel widgets: QuickViewContainer and QuickViewPropertiesWidget.
Used for previewing file content or file metadata in the opposite file panel.
"""
from __future__ import annotations

import datetime
import hashlib
import os
import stat
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QLabel,
    QGroupBox, QFormLayout, QCheckBox, QFrame, QStyle, QApplication
)

from ..core.i18n import tr, on_language_changed
from ..core.fs_model import FileEntry
from .universal_viewer.dialog import UniversalViewerDialog
from .universal_viewer.text_panel import TextPanel
from .universal_viewer.media_panel import MediaPanel
from .universal_viewer.pdf_panel import PdfPanel
from .universal_viewer.data_panel import DataPanel
from .universal_viewer.document_panel import DocumentPanel
from .image_viewer import is_image_file


class HashWorker(QThread):
    """Background worker for computing MD5 and SHA256 hashes of a file."""
    finished_hash = Signal(str, str)

    def __init__(self, filepath: str, parent=None) -> None:
        super().__init__(parent)
        self.filepath = filepath

    def run(self) -> None:
        md5 = hashlib.md5()
        sha256 = hashlib.sha256()
        try:
            with open(self.filepath, "rb") as f:
                while chunk := f.read(65536):
                    md5.update(chunk)
                    sha256.update(chunk)
            self.finished_hash.emit(md5.hexdigest(), sha256.hexdigest())
        except Exception:
            self.finished_hash.emit("N/A", "N/A")


class QuickViewPropertiesWidget(QWidget):
    """Fallback widget displaying file metadata, permissions matrix, and stats/hashes."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._hash_worker: HashWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Header card (Icon + Name + Path)
        header_box = QFrame(self)
        header_box.setFrameShape(QFrame.Shape.StyledPanel)
        header_layout = QHBoxLayout(header_box)
        
        self.icon_lbl = QLabel(header_box)
        self.icon_lbl.setFixedSize(48, 48)
        self.icon_lbl.setScaledContents(True)

        info_layout = QVBoxLayout()
        self.filename_lbl = QLabel(header_box)
        self.filename_lbl.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.filename_lbl.setWordWrap(True)

        self.path_lbl = QLabel(header_box)
        self.path_lbl.setStyleSheet("color: gray; font-size: 11px;")
        self.path_lbl.setWordWrap(True)

        info_layout.addWidget(self.filename_lbl)
        info_layout.addWidget(self.path_lbl)
        header_layout.addWidget(self.icon_lbl)
        header_layout.addLayout(info_layout)
        layout.addWidget(header_box)

        # Metadata section
        self.meta_group = QGroupBox(tr("Metadata"), self)
        meta_form = QFormLayout(self.meta_group)

        self.lbl_full_path_title = QLabel(tr("Full Path:"))
        self.lbl_full_path_val = QLabel("", self.meta_group)
        self.lbl_full_path_val.setWordWrap(True)

        self.lbl_size_title = QLabel(tr("Size:"))
        self.lbl_size_val = QLabel("", self.meta_group)

        self.lbl_mtime_title = QLabel(tr("Last Modified:"))
        self.lbl_mtime_val = QLabel("", self.meta_group)

        self.lbl_atime_title = QLabel(tr("Last Accessed:"))
        self.lbl_atime_val = QLabel("", self.meta_group)

        meta_form.addRow(self.lbl_full_path_title, self.lbl_full_path_val)
        meta_form.addRow(self.lbl_size_title, self.lbl_size_val)
        meta_form.addRow(self.lbl_mtime_title, self.lbl_mtime_val)
        meta_form.addRow(self.lbl_atime_title, self.lbl_atime_val)
        layout.addWidget(self.meta_group)

        # Permissions section
        self.perm_group = QGroupBox(tr("Permissions (UNIX)"), self)
        perm_layout = QVBoxLayout(self.perm_group)
        self.lbl_octal_mode_title = QLabel(tr("Octal Mode:"))
        self.octal_val_lbl = QLabel("", self.perm_group)
        self.octal_val_lbl.setStyleSheet("font-weight: bold;")

        oct_layout = QHBoxLayout()
        oct_layout.addWidget(self.lbl_octal_mode_title)
        oct_layout.addWidget(self.octal_val_lbl)
        oct_layout.addStretch()
        perm_layout.addLayout(oct_layout)

        matrix_layout = QHBoxLayout()
        self.owner_box = QGroupBox(tr("Owner"), self.perm_group)
        owner_form = QFormLayout(self.owner_box)
        self.chk_owner_r = QCheckBox(tr("Read"), self.owner_box); self.chk_owner_r.setEnabled(False)
        self.chk_owner_w = QCheckBox(tr("Write"), self.owner_box); self.chk_owner_w.setEnabled(False)
        self.chk_owner_x = QCheckBox(tr("Execute"), self.owner_box); self.chk_owner_x.setEnabled(False)
        owner_form.addRow(self.chk_owner_r)
        owner_form.addRow(self.chk_owner_w)
        owner_form.addRow(self.chk_owner_x)
        matrix_layout.addWidget(self.owner_box)

        self.group_box = QGroupBox(tr("Group"), self.perm_group)
        group_form = QFormLayout(self.group_box)
        self.chk_group_r = QCheckBox(tr("Read"), self.group_box); self.chk_group_r.setEnabled(False)
        self.chk_group_w = QCheckBox(tr("Write"), self.group_box); self.chk_group_w.setEnabled(False)
        self.chk_group_x = QCheckBox(tr("Execute"), self.group_box); self.chk_group_x.setEnabled(False)
        group_form.addRow(self.chk_group_r)
        group_form.addRow(self.chk_group_w)
        group_form.addRow(self.chk_group_x)
        matrix_layout.addWidget(self.group_box)

        self.other_box = QGroupBox(tr("Others"), self.perm_group)
        other_form = QFormLayout(self.other_box)
        self.chk_other_r = QCheckBox(tr("Read"), self.other_box); self.chk_other_r.setEnabled(False)
        self.chk_other_w = QCheckBox(tr("Write"), self.other_box); self.chk_other_w.setEnabled(False)
        self.chk_other_x = QCheckBox(tr("Execute"), self.other_box); self.chk_other_x.setEnabled(False)
        other_form.addRow(self.chk_other_r)
        other_form.addRow(self.chk_other_w)
        other_form.addRow(self.chk_other_x)
        matrix_layout.addWidget(self.other_box)

        perm_layout.addLayout(matrix_layout)
        layout.addWidget(self.perm_group)

        # Hash / Stats Section
        self.hash_group = QGroupBox(tr("Checksums / Stats"), self)
        hash_form = QFormLayout(self.hash_group)
        self.lbl_md5_title = QLabel(tr("MD5:"))
        self.lbl_md5_val = QLabel(tr("Calculating..."), self.hash_group)
        self.lbl_sha256_title = QLabel(tr("SHA256:"))
        self.lbl_sha256_val = QLabel(tr("Calculating..."), self.hash_group)
        hash_form.addRow(self.lbl_md5_title, self.lbl_md5_val)
        hash_form.addRow(self.lbl_sha256_title, self.lbl_sha256_val)
        layout.addWidget(self.hash_group)

        layout.addStretch()
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    def load_file(self, filepath: str, entry: FileEntry | None = None) -> None:
        self.filepath = filepath
        name = os.path.basename(filepath) or filepath
        self.filename_lbl.setText(name)
        self.path_lbl.setText(filepath)
        self.lbl_full_path_val.setText(filepath)

        # Set default icon
        style = QApplication.style()
        if os.path.isdir(filepath):
            icon = style.standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        else:
            icon = style.standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self.icon_lbl.setPixmap(icon.pixmap(48, 48))

        try:
            st = os.stat(filepath, follow_symlinks=False)
            size_bytes = st.st_size
            if os.path.isdir(filepath):
                self.lbl_size_val.setText(tr("Directory"))
            else:
                self.lbl_size_val.setText(f"{size_bytes:,} bytes ({self._format_size(size_bytes)})")

            mtime_str = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            atime_str = datetime.datetime.fromtimestamp(st.st_atime).strftime("%Y-%m-%d %H:%M:%S")
            self.lbl_mtime_val.setText(mtime_str)
            self.lbl_atime_val.setText(atime_str)

            mode = st.st_mode
            octal_str = oct(mode & 0o777)[2:].zfill(4)
            self.octal_val_lbl.setText(octal_str)

            self.chk_owner_r.setChecked(bool(mode & stat.S_IRUSR))
            self.chk_owner_w.setChecked(bool(mode & stat.S_IWUSR))
            self.chk_owner_x.setChecked(bool(mode & stat.S_IXUSR))
            self.chk_group_r.setChecked(bool(mode & stat.S_IRGRP))
            self.chk_group_w.setChecked(bool(mode & stat.S_IWGRP))
            self.chk_group_x.setChecked(bool(mode & stat.S_IXGRP))
            self.chk_other_r.setChecked(bool(mode & stat.S_IROTH))
            self.chk_other_w.setChecked(bool(mode & stat.S_IWOTH))
            self.chk_other_x.setChecked(bool(mode & stat.S_IXOTH))

            # Hashes / directory stats
            if self._hash_worker and self._hash_worker.isRunning():
                self._hash_worker.terminate()
                self._hash_worker.wait()

            if os.path.isfile(filepath):
                self.lbl_md5_val.setText(tr("Calculating..."))
                self.lbl_sha256_val.setText(tr("Calculating..."))
                self._hash_worker = HashWorker(filepath, self)
                self._hash_worker.finished_hash.connect(self._on_hash_finished)
                self._hash_worker.start()
            else:
                try:
                    entries = os.listdir(filepath)
                    files_cnt = sum(1 for e in entries if os.path.isfile(os.path.join(filepath, e)))
                    dirs_cnt = sum(1 for e in entries if os.path.isdir(os.path.join(filepath, e)))
                    self.lbl_md5_title.setText(tr("Contents:"))
                    self.lbl_md5_val.setText(tr("%d files, %d folders") % (files_cnt, dirs_cnt))
                    self.lbl_sha256_title.setText("")
                    self.lbl_sha256_val.setText("")
                except OSError:
                    self.lbl_md5_val.setText(tr("N/A"))
                    self.lbl_sha256_val.setText(tr("N/A"))
        except OSError as e:
            self.lbl_size_val.setText(tr("Error reading file: %s") % str(e))

    def _on_hash_finished(self, md5: str, sha256: str) -> None:
        self.lbl_md5_title.setText(tr("MD5:"))
        self.lbl_md5_val.setText(md5)
        self.lbl_sha256_title.setText(tr("SHA256:"))
        self.lbl_sha256_val.setText(sha256)

    @staticmethod
    def _format_size(size: float) -> str:
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if abs(size) < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} PB"

    def retranslate_ui(self) -> None:
        self.meta_group.setTitle(tr("Metadata"))
        self.lbl_full_path_title.setText(tr("Full Path:"))
        self.lbl_size_title.setText(tr("Size:"))
        self.lbl_mtime_title.setText(tr("Last Modified:"))
        self.lbl_atime_title.setText(tr("Last Accessed:"))
        self.perm_group.setTitle(tr("Permissions (UNIX)"))
        self.lbl_octal_mode_title.setText(tr("Octal Mode:"))
        self.owner_box.setTitle(tr("Owner"))
        self.group_box.setTitle(tr("Group"))
        self.other_box.setTitle(tr("Others"))
        self.chk_owner_r.setText(tr("Read"))
        self.chk_owner_w.setText(tr("Write"))
        self.chk_owner_x.setText(tr("Execute"))
        self.chk_group_r.setText(tr("Read"))
        self.chk_group_w.setText(tr("Write"))
        self.chk_group_x.setText(tr("Execute"))
        self.chk_other_r.setText(tr("Read"))
        self.chk_other_w.setText(tr("Write"))
        self.chk_other_x.setText(tr("Execute"))
        self.hash_group.setTitle(tr("Checksums / Stats"))


class QuickViewContainer(QWidget):
    """Host container for Quick View embedded preview or fallback properties."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_filepath: str = ""
        self._current_viewer_panel: QWidget | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack)

        # Index 1: Properties Fallback Widget
        self.properties_widget = QuickViewPropertiesWidget(self.stack)
        self.stack.addWidget(self.properties_widget)

    def load_file(self, filepath: str, entry: FileEntry | None = None) -> None:
        self.current_filepath = filepath
        self.cleanup()

        if not filepath or not os.path.exists(filepath) or os.path.isdir(filepath):
            self.properties_widget.load_file(filepath, entry)
            self.stack.setCurrentIndex(1)
            return

        ext = Path(filepath).suffix.lower()
        panel = self._create_viewer_panel(ext, filepath)
        if panel is not None:
            self._current_viewer_panel = panel
            self.stack.addWidget(panel)
            self.stack.setCurrentWidget(panel)
            if hasattr(panel, "load"):
                panel.load(filepath)
        else:
            self.properties_widget.load_file(filepath, entry)
            self.stack.setCurrentWidget(self.properties_widget)

    def _create_viewer_panel(self, ext: str, filepath: str) -> QWidget | None:
        if ext in PdfPanel.SUPPORTED_EXTENSIONS:
            try:
                from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
                return PdfPanel(self)
            except ImportError:
                pass
        if ext in MediaPanel.SUPPORTED_EXTENSIONS:
            return MediaPanel(self)
        if ext in DocumentPanel.SUPPORTED_EXTENSIONS:
            try:
                import docx  # noqa: F401
                return DocumentPanel(self)
            except ImportError:
                pass
        if ext in DataPanel.SUPPORTED_EXTENSIONS:
            return DataPanel(self)
        if is_image_file(filepath):
            from .image_viewer import ImageViewerDialog
            # Return custom widget or TextPanel fallback for text-decodable files
            return TextPanel(self)
        
        # Check if plain text
        try:
            with open(filepath, "rb") as f:
                chunk = f.read(1024)
                if b"\x00" not in chunk:  # text file heuristic
                    return TextPanel(self)
        except OSError:
            pass
        return None

    def clear(self) -> None:
        self.cleanup()
        self.current_filepath = ""

    def cleanup(self) -> None:
        if self._current_viewer_panel is not None:
            if hasattr(self._current_viewer_panel, "cleanup"):
                self._current_viewer_panel.cleanup()
            self.stack.removeWidget(self._current_viewer_panel)
            self._current_viewer_panel.deleteLater()
            self._current_viewer_panel = None
```

- [ ] **Step 4: Run unit tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_quick_view.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 1**

```bash
git add src/atbcmder/ui/quick_view_panel.py tests/test_quick_view.py
git commit -m "feat: add QuickViewContainer and QuickViewPropertiesWidget"
```

---

### Task 2: Integrate `QuickViewContainer` into `FilePanel`

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `tests/test_quick_view.py`

**Interfaces:**
- Consumes: `QuickViewContainer` from `src.atbcmder.ui.quick_view_panel`
- Produces in `FilePanel`:
  - `set_quick_view_mode(enabled: bool) -> None`
  - `is_quick_view_active() -> bool`
  - `update_quick_view(filepath: str, entry: FileEntry | None = None) -> None`

- [ ] **Step 1: Write failing unit test for FilePanel Quick View toggle**

```python
# append to tests/test_quick_view.py
def test_file_panel_quick_view_mode(qapp, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    
    panel = FilePanel(str(tmp_path), side="left")
    assert not panel.is_quick_view_active()
    
    panel.set_quick_view_mode(True)
    assert panel.is_quick_view_active()
    
    test_file = tmp_path / "foo.txt"
    test_file.write_text("bar")
    panel.update_quick_view(str(test_file))
    
    panel.set_quick_view_mode(False)
    assert not panel.is_quick_view_active()
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_quick_view.py::test_file_panel_quick_view_mode -v`
Expected: FAIL (AttributeError: 'FilePanel' object has no attribute 'is_quick_view_active')

- [ ] **Step 3: Modify `FilePanel` to host `QuickViewContainer` in a `QStackedWidget`**

In `src/atbcmder/ui/file_panel.py`:
- Import `QuickViewContainer` from `.quick_view_panel`.
- In `FilePanel.__init__`, wrap `self.table_view` in a `QStackedWidget` (`self.main_stack`).
- Add `self._quick_view_active = False` and `self._quick_view_container: QuickViewContainer | None = None`.
- Implement `set_quick_view_mode(enabled: bool)`, `is_quick_view_active() -> bool`, and `update_quick_view(filepath: str, entry: FileEntry | None = None)`.

```python
# Add to FilePanel class in src/atbcmder/ui/file_panel.py:

    def set_quick_view_mode(self, enabled: bool) -> None:
        if self._quick_view_active == enabled:
            return
        self._quick_view_active = enabled
        if enabled:
            if self._quick_view_container is None:
                from .quick_view_panel import QuickViewContainer
                self._quick_view_container = QuickViewContainer(self)
                self.main_stack.addWidget(self._quick_view_container)
            self.main_stack.setCurrentWidget(self._quick_view_container)
        else:
            if self._quick_view_container is not None:
                self._quick_view_container.clear()
            self.main_stack.setCurrentWidget(self.table_view)

    def is_quick_view_active(self) -> bool:
        return self._quick_view_active

    def update_quick_view(self, filepath: str, entry: FileEntry | None = None) -> None:
        if self._quick_view_active and self._quick_view_container is not None:
            self._quick_view_container.load_file(filepath, entry)
```

- [ ] **Step 4: Run tests to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_quick_view.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 2**

```bash
git add src/atbcmder/ui/file_panel.py tests/test_quick_view.py
git commit -m "feat: integrate QuickViewContainer stack into FilePanel"
```

---

### Task 3: MainWindow Wiring (`cm_QuickView`, Selection Change Listener, and Symmetric Flip)

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `tests/test_quick_view.py`

**Interfaces:**
- Consumes: `FilePanel.set_quick_view_mode`, `FilePanel.update_quick_view`
- Produces in `MainWindow`:
  - `cmd_QuickView(checked: bool | None = None) -> None`
  - Active selection change listener & debounced Quick View updater
  - Symmetric flip in `_set_active_panel(panel: FilePanel)`

- [ ] **Step 1: Write failing integration test for cm_QuickView and active selection tracking**

```python
# append to tests/test_quick_view.py
def test_main_window_quick_view_command(qapp, tmp_path):
    from atbcmder.ui.main_window import MainWindow
    
    win = MainWindow(initial_left=str(tmp_path), initial_right=str(tmp_path))
    assert not win.left_panel.is_quick_view_active()
    assert not win.right_panel.is_quick_view_active()
    
    # Toggle cm_QuickView (activates on right_panel)
    win.cmd_QuickView()
    assert win.right_panel.is_quick_view_active()
    assert not win.left_panel.is_quick_view_active()
    
    # Toggle cm_QuickView again (closes right_panel Quick View)
    win.cmd_QuickView()
    assert not win.right_panel.is_quick_view_active()
    win.close()
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_quick_view.py::test_main_window_quick_view_command -v`
Expected: FAIL (AttributeError: 'MainWindow' object has no attribute 'cmd_QuickView')

- [ ] **Step 3: Implement `cm_QuickView`, selection signal connections, and Symmetric Flip in `MainWindow`**

In `src/atbcmder/ui/main_window.py`:
1. Add `cmd_QuickView` action and register `cm_QuickView` with shortcut `Ctrl+Q`.
2. In `_setup_connections` / `_set_active_panel`, connect active panel table view's `selectionModel().currentChanged` to `_on_active_panel_selection_changed`.
3. Implement `_on_active_panel_selection_changed` with a 100ms single-shot `QTimer` to call `opposite_panel.update_quick_view(selected_path)`.
4. Update `_set_active_panel(panel)` to perform symmetric flipping:
   If `panel.is_quick_view_active()` is True when `panel` becomes active:
   - Turn off Quick View on `panel` (`panel.set_quick_view_mode(False)`).
   - Turn on Quick View on `self._opposite_panel()` (`opp.set_quick_view_mode(True)`).
   - Immediately update Quick View on `self._opposite_panel()` with `panel`'s active selection.

```python
# In src/atbcmder/ui/main_window.py:

    def cmd_QuickView(self, checked: bool | None = None) -> None:
        """Toggle Quick View Panel in the opposite file panel (cm_QuickView)."""
        opp = self._opposite_panel()
        if opp is None:
            return
        
        is_active = opp.is_quick_view_active()
        opp.set_quick_view_mode(not is_active)
        if not is_active:
            self._update_quick_view_target()

    def _update_quick_view_target(self) -> None:
        act = self.active_panel
        opp = self._opposite_panel()
        if act and opp and opp.is_quick_view_active():
            entry = act.get_active_entry()
            path = entry.full_path if entry else ""
            opp.update_quick_view(path, entry)
```

- [ ] **Step 4: Run all tests to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_quick_view.py -v`
Expected: PASS

- [ ] **Step 5: Run full project test suite**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests pass.

- [ ] **Step 6: Commit Task 3**

```bash
git add src/atbcmder/ui/main_window.py tests/test_quick_view.py
git commit -m "feat: bind cm_QuickView command and implement symmetric quick view flipping"
```
