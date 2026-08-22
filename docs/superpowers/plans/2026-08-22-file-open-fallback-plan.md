# Smart File Open Dispatch & System Default Fallback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement intelligent file opening dispatch so that double-clicking or pressing Enter on unsupported files (such as `.dmg`, `.pkg`, `.exe`, etc.) automatically opens them using the operating system's default handler, while preserving rich internal viewers for supported files and full Hex inspection on explicit F3 view.

**Architecture:** A standalone detector module `atbcmder.core.file_type_detector` evaluates files across 5 layers (dedicated panel formats, fast binary blacklist, known code/text whitelist, MIME type, and safe 8KB null-byte sniffing). `MainWindow._open_file` uses this detector to route supported files to internal viewers and unsupported files to `QDesktopServices.openUrl`. `UniversalViewerDialog` adds an "Open with System" action (`Ctrl+O`) for quick transition from Hex inspection.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, pytest-qt.

## Global Constraints

- Source files strictly in `src/atbcmder/core/` and `src/atbcmder/ui/`.
- All user-facing strings must be wrapped with `tr()` for i18n.
- All functions fully type-annotated (`def func(x: str) -> bool:`).
- Safe error handling: no bare `except:`, safe handling of non-ASCII paths, 0-byte files, and OS launch errors.
- Fast I/O: content sniffing is capped at the first 8,192 bytes.

---

### Task 1: Multi-Layer File Type Detector (`file_type_detector.py`)

**Files:**
- Create: `src/atbcmder/core/file_type_detector.py`
- Test: `tests/test_file_type_detector.py`

**Interfaces:**
- Produces:
  - `is_viewer_supported(filepath: str) -> bool`
  - `is_known_binary_extension(ext: str) -> bool`
  - `is_known_text_extension(ext: str) -> bool`

- [ ] **Step 1: Write the failing test for `file_type_detector`**

```python
# tests/test_file_type_detector.py
import os
import tempfile
import pytest
from atbcmder.core.file_type_detector import (
    is_viewer_supported,
    is_known_binary_extension,
    is_known_text_extension,
)

def test_panel_extensions_supported():
    assert is_viewer_supported("test.png") is True
    assert is_viewer_supported("test.jpg") is True
    assert is_viewer_supported("test.mp4") is True
    assert is_viewer_supported("test.mp3") is True
    assert is_viewer_supported("test.epub") is True
    assert is_viewer_supported("test.json") is True

def test_binary_blacklist_rejected():
    assert is_known_binary_extension(".dmg") is True
    assert is_known_binary_extension(".pkg") is True
    assert is_known_binary_extension(".exe") is True
    assert is_known_binary_extension(".iso") is True
    assert is_known_binary_extension(".pages") is True
    assert is_viewer_supported("installer.dmg") is False
    assert is_viewer_supported("archive.iso") is False
    assert is_viewer_supported("program.exe") is False
    assert is_viewer_supported("document.pages") is False

def test_code_and_text_extensions_supported():
    assert is_known_text_extension(".py") is True
    assert is_known_text_extension(".txt") is True
    assert is_known_text_extension(".md") is True
    assert is_known_text_extension(".rs") is True
    assert is_known_text_extension(".yml") is True
    assert is_viewer_supported("main.py") is True
    assert is_viewer_supported("notes.txt") is True
    assert is_viewer_supported("README.md") is True
    assert is_viewer_supported("config.yaml") is True

def test_content_sniffing_for_unknown_extensions(tmp_path):
    # Extensionless text file
    txt_file = tmp_path / "LICENSE"
    txt_file.write_text("MIT License\nCopyright 2026", encoding="utf-8")
    assert is_viewer_supported(str(txt_file)) is True

    # Empty file
    empty_file = tmp_path / "empty_file"
    empty_file.write_bytes(b"")
    assert is_viewer_supported(str(empty_file)) is True

    # Extensionless binary file with null byte
    bin_file = tmp_path / "custom_binary"
    bin_file.write_bytes(b"\x7fELF\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00")
    assert is_viewer_supported(str(bin_file)) is False

    # Unknown extension with binary content
    dat_bin = tmp_path / "sample.dat"
    dat_bin.write_bytes(b"DATA\x00\x01\x02\x03\xff")
    assert is_viewer_supported(str(dat_bin)) is False

    # Unknown extension with plain text content
    dat_txt = tmp_path / "sample_text.dat"
    dat_txt.write_text("key1=value1\nkey2=value2", encoding="utf-8")
    assert is_viewer_supported(str(dat_txt)) is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_type_detector.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.core.file_type_detector'`

- [ ] **Step 3: Implement `src/atbcmder/core/file_type_detector.py`**

```python
"""Multi-layer file type detector for viewer compatibility and system default fallback."""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path

# Layer 2: Fast rejection blacklist for system, binary, package, and proprietary files
KNOWN_BINARY_EXTS: frozenset[str] = frozenset({
    # OS installers & packages
    ".dmg", ".pkg", ".app", ".exe", ".msi", ".deb", ".rpm", ".apk", ".ipa",
    # Disk images & raw containers
    ".iso", ".img", ".vdi", ".vmdk", ".qcow2",
    # System binaries & compiled libraries
    ".dylib", ".so", ".dll", ".bin", ".o", ".a", ".lib", ".class", ".pyc", ".pyd",
    # Proprietary office & design formats without built-in viewer support
    ".pages", ".numbers", ".key", ".pptx", ".ppt", ".xlsx", ".xls", ".vsd",
    ".sketch", ".psd", ".ai", ".blend", ".max", ".3ds",
    # Fonts
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
})

# Layer 3: Known programming, markup, and configuration extensions
KNOWN_TEXT_EXTS: frozenset[str] = frozenset({
    # Plain text & docs
    ".txt", ".text", ".md", ".markdown", ".mdown", ".mkd", ".rst", ".log",
    ".csv", ".tsv", ".diff", ".patch",
    # Programming languages
    ".py", ".pyw", ".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".hh", ".cs",
    ".java", ".kt", ".kts", ".swift", ".go", ".rs", ".rb", ".php", ".pl", ".pm",
    ".lua", ".pas", ".pp", ".inc", ".d", ".dart", ".scala", ".groovy", ".r",
    # Web & UI
    ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte",
    ".html", ".htm", ".xhtml", ".css", ".scss", ".sass", ".less",
    # Config & serialization
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".xml",
    ".plist", ".properties", ".env", ".proto", ".graphql", ".gql",
    # Shell & scripts
    ".sh", ".bash", ".zsh", ".fish", ".bat", ".cmd", ".ps1", ".psm1",
    # Database & build
    ".sql", ".dockerfile", ".cmake", ".makefile", ".mak", ".gradle",
})


def is_known_binary_extension(ext: str) -> bool:
    """Return True if *ext* is in the explicit binary/unsupported blacklist."""
    return ext.lower() in KNOWN_BINARY_EXTS


def is_known_text_extension(ext: str) -> bool:
    """Return True if *ext* is in the recognized text/source code whitelist."""
    return ext.lower() in KNOWN_TEXT_EXTS


def is_viewer_supported(filepath: str) -> bool:
    """Determine whether *filepath* can be rendered by ATBCmder's built-in viewers.

    Evaluation follows 5 layers:
    1. Dedicated viewer panel extensions (Image, Media, PDF, EPUB, DOCX, JSON)
    2. Fast binary / installer / package blacklist
    3. Known text and source code extensions whitelist
    4. MIME type detection (text/*, image/*, audio/*, video/*)
    5. Content sniffing (reading first 8KB to check for null bytes)
    """
    if not filepath:
        return False

    ext = Path(filepath).suffix.lower()

    # Layer 1: Dedicated panel format checks
    from atbcmder.ui.universal_viewer.image_panel import ImagePanel
    if ext in ImagePanel.SUPPORTED_EXTENSIONS:
        return True

    from atbcmder.ui.universal_viewer.media_panel import MediaPanel
    if ext in MediaPanel.SUPPORTED_EXTENSIONS:
        return True

    from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel
    if ext in PdfPanel.SUPPORTED_EXTENSIONS:
        try:
            from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
            return True
        except ImportError:
            return False

    from atbcmder.ui.universal_viewer.epub_panel import EpubPanel
    if ext in EpubPanel.SUPPORTED_EXTENSIONS:
        return True

    from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
    if ext in DocumentPanel.SUPPORTED_EXTENSIONS:
        try:
            import docx  # noqa: F401
            return True
        except ImportError:
            return False

    from atbcmder.ui.universal_viewer.data_panel import DataPanel
    if ext in DataPanel.SUPPORTED_EXTENSIONS:
        return True

    # Layer 2: Fast rejection blacklist
    if is_known_binary_extension(ext):
        return False

    # Layer 3: Known text & source code whitelist
    if is_known_text_extension(ext):
        return True

    # Layer 4: MIME type detection
    mime_type, _ = mimetypes.guess_type(filepath)
    if mime_type:
        main_type = mime_type.split("/", 1)[0].lower()
        if main_type in ("text", "image", "audio", "video"):
            return True

    # Layer 5: Safe content sniffing (first 8KB)
    if os.path.isfile(filepath):
        try:
            with open(filepath, "rb") as f:
                sample = f.read(8192)
            if not sample:
                return True  # Empty file is safe to view as text
            if b"\x00" in sample:
                return False  # Null bytes indicate binary
            # Check for excessive non-printable control characters
            control_chars = sum(
                1 for b in sample
                if b < 32 and b not in (9, 10, 13)  # \t, \n, \r are allowed
            )
            if control_chars / len(sample) > 0.30:
                return False
            # Verify if sample can be decoded
            sample.decode("utf-8")
            return True
        except (UnicodeDecodeError, OSError):
            return False

    return False
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_type_detector.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/file_type_detector.py tests/test_file_type_detector.py
git commit -m "feat: add multi-layer file type detector for viewer support"
```

---

### Task 2: Wire Smart Dispatch into File Activation (`_open_file`)

**Files:**
- Modify: `src/atbcmder/ui/main_window.py:2499-2517`
- Test: `tests/test_open_file_dispatch.py`

**Interfaces:**
- Consumes: `is_viewer_supported` from `atbcmder.core.file_type_detector`
- Modifies: `MainWindow._open_file(filepath: str) -> None`

- [ ] **Step 1: Write the failing test for `_open_file` dispatch**

```python
# tests/test_open_file_dispatch.py
from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow

@pytest.fixture
def main_win(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    return win

def test_open_file_supported_format_opens_viewer(main_win, tmp_path):
    txt_file = tmp_path / "test.txt"
    txt_file.write_text("Hello World", encoding="utf-8")

    with patch.object(main_win, "_show_viewer") as mock_show:
        main_win._open_file(str(txt_file))
        assert mock_show.called

def test_open_file_unsupported_dmg_opens_system(main_win, tmp_path):
    dmg_file = tmp_path / "installer.dmg"
    dmg_file.write_bytes(b"\x00\x01\x02\x03")

    with patch("PySide6.QtGui.QDesktopServices.openUrl") as mock_open_url:
        mock_open_url.return_value = True
        main_win._open_file(str(dmg_file))
        assert mock_open_url.called
        args, _ = mock_open_url.call_args
        assert args[0] == QUrl.fromLocalFile(str(dmg_file))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_open_file_dispatch.py -v`
Expected: FAIL (currently `_open_file` opens `UniversalViewerDialog` unconditionally).

- [ ] **Step 3: Update `MainWindow._open_file` in `src/atbcmder/ui/main_window.py`**

```python
    def _open_file(self, filepath: str) -> None:
        """Open a file — uses internal viewer for supported formats, falls back to system default."""
        if filepath.startswith("vfs://"):
            self._open_vfs_file(filepath)
            return

        from atbcmder.core.file_associations import AssociationManager
        assoc_mgr = AssociationManager()
        matching_assocs = assoc_mgr.match(filepath)
        if matching_assocs:
            default_action = matching_assocs[0].default_action
            if default_action:
                self._execute_file_action(default_action, filepath)
                return

        from atbcmder.core.file_type_detector import is_viewer_supported

        if not is_viewer_supported(filepath):
            from PySide6.QtGui import QDesktopServices
            work_dir = os.path.dirname(filepath)
            write_log(
                f"Launch external: Filename={filepath} / Param= / WorkDir={work_dir}",
                categories=[LogCategory.COMMAND_LINE_EXECUTION],
                status=LogStatus.INFORMATION,
                respect_status_filter=False,
            )
            success = QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(filepath)))
            result = "Success!" if success else "Failed!"
            write_log(
                f"Result external: Result={result} / Filename={filepath} / Param= / WorkDir={work_dir}",
                categories=[LogCategory.COMMAND_LINE_EXECUTION],
                status=LogStatus.INFORMATION,
                respect_status_filter=False,
            )
            if not success:
                self.statusBar().showMessage(tr("Could not open file with default application: %s") % filepath, 4000)
            return

        if is_image_file(filepath):
            image_list, current_idx = self._build_image_list(filepath)
            self._show_viewer(ImageViewerDialog(filepath, image_list, current_idx, self))
            return

        if filepath.lower().endswith(AUDIO_EXTS):
            self.cmd_View()
            return

        from atbcmder.ui.universal_viewer import UniversalViewerDialog
        file_list = self._get_panel_file_list()
        self._show_viewer(UniversalViewerDialog(filepath, self, file_list=file_list))
```

Also update `_open_vfs_file` to support fallback for unsupported VFS files:
```python
        from atbcmder.core.file_type_detector import is_viewer_supported
        if not is_viewer_supported(tmp_path):
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(tmp_path))
            return
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_open_file_dispatch.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_open_file_dispatch.py
git commit -m "feat: smart file activation dispatch with OS default fallback"
```

---

### Task 3: UniversalViewerDialog "Open with System" Action

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/dialog.py:120-137`
- Test: `tests/test_universal_viewer_system_open.py`

**Interfaces:**
- Produces:
  - `UniversalViewerDialog._action_open_system: QAction`
  - `UniversalViewerDialog.open_with_system() -> bool`

- [ ] **Step 1: Write the failing test for `open_with_system`**

```python
# tests/test_universal_viewer_system_open.py
from unittest.mock import patch
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

def test_universal_viewer_open_with_system(qtbot, tmp_path):
    sample_file = tmp_path / "binary.bin"
    sample_file.write_bytes(b"\x00\x01\x02\x03")

    viewer = UniversalViewerDialog(str(sample_file))
    qtbot.addWidget(viewer)

    with patch("PySide6.QtGui.QDesktopServices.openUrl") as mock_open:
        mock_open.return_value = True
        success = viewer.open_with_system()
        assert success is True
        mock_open.assert_called_once_with(QUrl.fromLocalFile(str(sample_file)))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_universal_viewer_system_open.py -v`
Expected: FAIL with `AttributeError: 'UniversalViewerDialog' object has no attribute 'open_with_system'`

- [ ] **Step 3: Add `_action_open_system` and `open_with_system` to `UniversalViewerDialog`**

In `src/atbcmder/ui/universal_viewer/dialog.py`:
Add action in `_setup_toolbar`:
```python
        # Open with System Default
        self._action_open_system = QAction(tr("Open in System (Ctrl+O)"), self)
        self._action_open_system.setToolTip(tr("Open file in default system application (Ctrl+O)"))
        self._action_open_system.setShortcut("Ctrl+O")
        self._action_open_system.triggered.connect(self.open_with_system)
        self.toolbar.addAction(self._action_open_system)
```
Add method:
```python
    def open_with_system(self) -> bool:
        """Open the currently viewed file with the operating system default application."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        return QDesktopServices.openUrl(QUrl.fromLocalFile(self.filepath))
```

Update `retranslate_ui`:
```python
        self._action_open_system.setText(tr("Open in System (Ctrl+O)"))
        self._action_open_system.setToolTip(tr("Open file in default system application (Ctrl+O)"))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_universal_viewer_system_open.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/dialog.py tests/test_universal_viewer_system_open.py
git commit -m "feat: add open with system action to UniversalViewerDialog"
```

---

### Task 4: Full Regression & Integration Verification

**Files:**
- Run all existing viewer and file panel test suites:
  - `tests/test_file_type_detector.py`
  - `tests/test_open_file_dispatch.py`
  - `tests/test_universal_viewer_system_open.py`
  - `tests/test_universal_viewer_dialog.py`
  - `tests/test_viewer_text_panel.py`

- [ ] **Step 1: Run full pytest suite**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests pass.

- [ ] **Step 2: Commit any cleanups or final documentation adjustments**

```bash
git add .
git commit -m "chore: complete file open dispatch and fallback implementation"
```
