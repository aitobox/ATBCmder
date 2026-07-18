# Version Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a centralized version management system driven by `ReleaseNote.md`.

**Architecture:** A new `version_manager.py` reads `ReleaseNote.md` to extract the current version and release history. `__init__.py` uses this to set `__version__`. On application startup, the configuration (`LastVersion`) is checked against the current version, and a `WhatsNewDialog` is shown if an upgrade is detected.

**Tech Stack:** Python 3.12+, PySide6, pytest

## Global Constraints

- Must fall back gracefully if `ReleaseNote.md` is missing.
- Should use PySide6 standard components (e.g., `QTextBrowser` for Markdown rendering).

---

### Task 1: Create Baseline ReleaseNote.md

**Files:**
- Create: `src/atbcmder/resources/ReleaseNote.md`

**Interfaces:**
- Consumes: N/A
- Produces: The markdown file to be parsed by later tasks.

- [ ] **Step 1: Write the initial release notes file**

```markdown
CurrentVersion: 1.0.0

Release Note:
===========

## 1.0.0 (2026-07-18)

> Initial implementation of the Python port of ATBCmder.
```
*(Write this to `src/atbcmder/resources/ReleaseNote.md`)*

- [ ] **Step 2: Commit**

```bash
git add src/atbcmder/resources/ReleaseNote.md
git commit -m "feat: add initial ReleaseNote.md"
```

---

### Task 2: Implement Version Manager

**Files:**
- Create: `src/atbcmder/core/version_manager.py`
- Create: `tests/test_version_manager.py`

**Interfaces:**
- Consumes: `src/atbcmder/resources/ReleaseNote.md`
- Produces: `get_current_version() -> str`, `get_release_notes(version: str) -> str`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_version_manager.py
from atbcmder.core.version_manager import get_current_version, get_release_notes

def test_get_current_version(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote.md"
    mock_file.write_text("CurrentVersion: 1.2.3\\n\\nRelease Note:\\n===========\\n\\n## 1.2.3 (2026-07-18)\\n\\n> Fixed bugs.", encoding="utf-8")
    
    # Mock the path logic in version_manager if necessary, or pass path directly
    # For simplicity, we can have a _parse_version(text) helper to test logic
    from atbcmder.core import version_manager
    assert version_manager._parse_current_version(mock_file.read_text(encoding="utf-8")) == "1.2.3"
    assert "Fixed bugs." in version_manager._parse_release_notes(mock_file.read_text(encoding="utf-8"), "1.2.3")

def test_fallback_version():
    from atbcmder.core import version_manager
    assert version_manager._parse_current_version("") == "0.0.0"
    assert version_manager._parse_release_notes("", "1.2.3") == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py -v`
Expected: FAIL with ModuleNotFoundError or AssertionError

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/core/version_manager.py
import re
from pathlib import Path

def _get_note_path() -> Path:
    return Path(__file__).parent.parent / "resources" / "ReleaseNote.md"

def _parse_current_version(text: str) -> str:
    match = re.search(r"^CurrentVersion:\s*([^\s]+)", text, re.MULTILINE)
    return match.group(1) if match else "0.0.0"

def _parse_release_notes(text: str, version: str) -> str:
    pattern = rf"(## {re.escape(version)}.*?(?=\n## |\Z))"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""

def get_current_version() -> str:
    try:
        text = _get_note_path().read_text(encoding="utf-8")
        return _parse_current_version(text)
    except Exception:
        return "0.0.0"

def get_release_notes(version: str) -> str:
    try:
        text = _get_note_path().read_text(encoding="utf-8")
        return _parse_release_notes(text, version)
    except Exception:
        return ""
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_version_manager.py src/atbcmder/core/version_manager.py
git commit -m "feat: implement version manager parsing"
```

---

### Task 3: Integrate Version Manager into __init__.py

**Files:**
- Modify: `src/atbcmder/__init__.py:2-2`

**Interfaces:**
- Consumes: `version_manager.get_current_version()`
- Produces: `__version__` string

- [ ] **Step 1: Modify `__init__.py`**

Replace:
```python
__version__ = "1.0.0"
```
With:
```python
from .core.version_manager import get_current_version
__version__ = get_current_version()
```

- [ ] **Step 2: Commit**

```bash
git add src/atbcmder/__init__.py
git commit -m "feat: use version_manager for __version__"
```

---

### Task 4: Implement WhatsNewDialog and Update AboutDialog

**Files:**
- Modify: `src/atbcmder/ui/dialogs.py`

**Interfaces:**
- Consumes: `atbcmder.__version__`, `get_release_notes`
- Produces: `WhatsNewDialog` class

- [ ] **Step 1: Add WhatsNewDialog and Update AboutDialog**

Modify `src/atbcmder/ui/dialogs.py` to import version info and add the new dialog:
```python
# Add at top:
from .. import __version__
from ..core.version_manager import get_release_notes
from PySide6.QtWidgets import QTextBrowser

# Inside AboutDialog.__init__:
        # Replace: self.ver_label = QLabel(tr("Version: 1.0.0 (Beta)"), self)
        self.ver_label = QLabel(tr(f"Version: {__version__}"), self)

# Inside AboutDialog.retranslate_ui:
        # Replace: self.ver_label.setText(tr("Version: 1.0.0 (Beta)"))
        self.ver_label.setText(tr(f"Version: {__version__}"))

# Add new class:
class WhatsNewDialog(QDialog):
    def __init__(self, parent=None, version: str = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("What's New in ATBCmder"))
        self.setFixedSize(500, 400)
        
        layout = QVBoxLayout(self)
        
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        
        if version is None:
            version = __version__
            
        notes = get_release_notes(version)
        if not notes:
            notes = f"No release notes found for version {version}."
            
        self.browser.setMarkdown(notes)
        layout.addWidget(self.browser)
        
        self.ok_btn = QPushButton(tr("OK"), self)
        self.ok_btn.clicked.connect(self.accept)
        
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        btn_layout.addWidget(self.ok_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
```

- [ ] **Step 2: Commit**

```bash
git add src/atbcmder/ui/dialogs.py
git commit -m "feat: add WhatsNewDialog and update AboutDialog version display"
```

---

### Task 5: App Startup Update Check

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `Config().get("System/LastVersion")`, `__version__`, `WhatsNewDialog`
- Produces: UI Popup on upgrade

- [ ] **Step 1: Implement startup check in MainWindow**

In `src/atbcmder/ui/main_window.py`, inside `MainWindow.__init__` (around line 124, after config setup but before showing):
```python
# Import WhatsNewDialog at the top from .dialogs
from .dialogs import WhatsNewDialog, AboutDialog, FileOpProgressDialog, OptionsDialog, OverwriteDialog
from .. import __version__

# Inside __init__ (e.g. at the end of the init method before returning):
        self._check_for_updates_on_startup()

# Add method to MainWindow:
    def _check_for_updates_on_startup(self) -> None:
        last_version = Config().get("System/LastVersion", "")
        if last_version and last_version != __version__:
            # Upgrade detected
            Config().set("System/LastVersion", __version__)
            QTimer.singleShot(500, self._show_whats_new)
        elif not last_version:
            # First run
            Config().set("System/LastVersion", __version__)

    def _show_whats_new(self) -> None:
        dlg = WhatsNewDialog(self)
        dlg.exec()
```

- [ ] **Step 2: Commit**

```bash
git add src/atbcmder/ui/main_window.py
git commit -m "feat: check for version upgrade on startup"
```

---

### Task 6: Wire up cm_CheckForNewVersion

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/core/commands/stub_commands.py`

**Interfaces:**
- Consumes: `WhatsNewDialog`
- Produces: `cm_CheckForNewVersion` command action

- [ ] **Step 1: Wire cm_CheckForNewVersion in MainWindow**

In `src/atbcmder/ui/main_window.py`, near the Help menu setup (around line 1334):
```python
        act_whats_new = QAction(tr("Check for New Version"), self)
        act_whats_new.triggered.connect(self.cmd_CheckForNewVersion)
        help_menu.addAction(act_whats_new)
        add_act("cm_CheckForNewVersion", act_whats_new)

# Add method to MainWindow:
    def cmd_CheckForNewVersion(self) -> None:
        self._show_whats_new()
```

- [ ] **Step 2: Remove from stub_commands.py**

In `src/atbcmder/core/commands/stub_commands.py`, remove `"cm_CheckForNewVersion",` from the `STUB_COMMANDS` list.

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/ui/main_window.py src/atbcmder/core/commands/stub_commands.py
git commit -m "feat: wire up cm_CheckForNewVersion command"
```
