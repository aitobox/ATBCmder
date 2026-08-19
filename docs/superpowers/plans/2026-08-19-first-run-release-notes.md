# First-Run & Upgrade Release Notes Dialog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Automatically display a rich "Release Notes" dialog upon the first launch after a clean installation or version upgrade in ATBCmder, with incremental changelog parsing and full historical changelog toggle.

**Architecture:** 
- In `default_config.xml`, leave `System/LastVersion` empty by default so fresh installs are detected, and adjust `manage_version.py` so it doesn't overwrite factory defaults with current version.
- In `version_manager.py`, add `get_incremental_release_notes(from_version, target_version)` with SemVer-based section parsing and Markdown filtering.
- In `dialogs.py`, upgrade `ReleaseNotesDialog` (aliasing `WhatsNewDialog`) with header icon/title, Markdown viewer, toggle between incremental and full history, and i18n support.
- In `main_window.py`, update `_check_for_updates_on_startup()` to detect first run or upgrade, save `System/LastVersion = __version__` immediately, and display `ReleaseNotesDialog` after a 500ms delay.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest

## Global Constraints
- Target branch / Dev environment: Python 3.12+, PySide6, macOS Fusion/Aqua style.
- Zero external dependencies: rely strictly on standard library (`re`, `pathlib`) and PySide6.
- i18n is mandatory: all user-facing strings must be wrapped in `tr()` and update in `retranslate_ui()`.
- Error handling: return graceful fallbacks, no bare `except:`.

---

### Task 1: Incremental Release Notes Parser in `version_manager.py`

**Files:**
- Modify: `src/atbcmder/core/version_manager.py`
- Test: `tests/test_version_manager.py`

**Interfaces:**
- Produces: `get_incremental_release_notes(from_version: str | None = None, target_version: str | None = None) -> str`
- Produces: `get_all_release_notes() -> str`

- [ ] **Step 1: Write the failing tests in `tests/test_version_manager.py`**

```python
# In tests/test_version_manager.py
import pytest
from atbcmder.core.version_manager import (
    get_current_version,
    get_release_notes,
    get_all_release_notes,
    get_incremental_release_notes,
)

SAMPLE_MARKDOWN = """CurrentVersion: 1.5.0

Release Note:
===========

## 1.5.0 (2026-08-17)

- Feature C in 1.5.0

## 1.4.9 (2026-08-17)

- Feature B in 1.4.9

## 1.4.8 (2026-08-16)

- Feature A in 1.4.8
"""

def test_get_incremental_release_notes_fresh_install(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    # Fresh install: from_version is None -> returns only 1.5.0 notes
    notes = get_incremental_release_notes(from_version=None, target_version="1.5.0")
    assert "## 1.5.0" in notes
    assert "Feature C in 1.5.0" in notes
    assert "## 1.4.9" not in notes
    assert "CurrentVersion:" not in notes
    assert "Release Note:" not in notes

def test_get_incremental_release_notes_upgrade_multi_version(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    # Upgrade from 1.4.8 to 1.5.0 -> returns 1.5.0 and 1.4.9 notes (excluding 1.4.8)
    notes = get_incremental_release_notes(from_version="1.4.8", target_version="1.5.0")
    assert "## 1.5.0" in notes
    assert "Feature C in 1.5.0" in notes
    assert "## 1.4.9" in notes
    assert "Feature B in 1.4.9" in notes
    assert "## 1.4.8" not in notes

def test_get_incremental_release_notes_invalid_from_version_fallback(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    # Invalid semver -> fallback to latest version note
    notes = get_incremental_release_notes(from_version="invalid_ver", target_version="1.5.0")
    assert "## 1.5.0" in notes
    assert "Feature C in 1.5.0" in notes
    assert "## 1.4.9" not in notes
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_version_manager.py -v`
Expected: FAIL with `ImportError: cannot import name 'get_incremental_release_notes'`

- [ ] **Step 3: Implement `get_incremental_release_notes` in `src/atbcmder/core/version_manager.py`**

```python
# src/atbcmder/core/version_manager.py
import re
from pathlib import Path
from typing import Tuple, List
from .i18n import current_language

def _get_note_path(lang: str = "en") -> Path:
    base_dir = Path(__file__).parent.parent / "resources" / "release"
    target_path = base_dir / f"ReleaseNote_{lang}.md"
    if target_path.exists():
        return target_path
    return base_dir / "ReleaseNote_en.md"

def _read_notes_text(lang: str = "en") -> str:
    try:
        return _get_note_path(lang).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""

def _parse_semver(version_str: str) -> Tuple[int, int, int]:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", version_str.strip())
    if not m:
        raise ValueError(f"Invalid semver version: {version_str}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))

def _parse_current_version(text: str) -> str:
    match = re.search(r"^CurrentVersion:\s*([^\s]+)", text, re.MULTILINE)
    return match.group(1) if match else "0.0.0"

def _parse_release_sections(text: str) -> List[Tuple[str, str]]:
    """Parse all '## <version> ...' sections returning [(version_str, section_text), ...]."""
    matches = list(re.finditer(r"^##\s+([0-9]+\.[0-9]+\.[0-9]+[^\s\n]*)(?:[^\n]*)\n", text, re.MULTILINE))
    if not matches:
        return []
    
    sections: List[Tuple[str, str]] = []
    for i, m in enumerate(matches):
        ver = m.group(1).strip()
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        section_content = text[start:end].strip()
        sections.append((ver, section_content))
    return sections

def _parse_release_notes(text: str, version: str) -> str:
    pattern = rf"(## {re.escape(version)}(?:\s+|$).*?(?=\n## |\Z))"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""

def get_current_version() -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return "0.0.0"
    return _parse_current_version(text)

def get_release_notes(version: str) -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return ""
    return _parse_release_notes(text, version)

def get_all_release_notes() -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return ""
    # Strip the CurrentVersion line and the Release Note header
    text = re.sub(r"^CurrentVersion:\s*[^\s]+\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^Release Note:\n=+\n\n", "", text, flags=re.MULTILINE)
    return text.strip()

def get_incremental_release_notes(from_version: str | None = None, target_version: str | None = None) -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return ""
    
    if not target_version:
        target_version = _parse_current_version(text)
    
    sections = _parse_release_sections(text)
    if not sections:
        return get_release_notes(target_version)
    
    if not from_version:
        # Fresh install: return only target_version section
        for ver, content in sections:
            if ver == target_version:
                return content
        return sections[0][1]
    
    try:
        from_semver = _parse_semver(from_version)
        target_semver = _parse_semver(target_version)
    except ValueError:
        # Fallback to single target_version note
        return get_release_notes(target_version) or sections[0][1]
    
    matched_contents = []
    for ver, content in sections:
        try:
            cur_semver = _parse_semver(ver)
            if from_semver < cur_semver <= target_semver:
                matched_contents.append(content)
        except ValueError:
            continue
    
    if matched_contents:
        return "\n\n".join(matched_contents)
    
    return get_release_notes(target_version) or sections[0][1]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src pytest tests/test_version_manager.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit changes**

---

### Task 2: Configuration & Release Script Adjustments

**Files:**
- Modify: `src/atbcmder/resources/default_config.xml:616`
- Modify: `scripts/manage_version.py:106-111`
- Modify: `tests/test_manage_version.py:73-92`

**Interfaces:**
- Ensures `default_config.xml` holds `<Item Value="" Key="System/LastVersion"/>`.
- Ensures `manage_version.py` ignores `System/LastVersion` so fresh installs remain empty.

- [ ] **Step 1: Write/Update tests in `tests/test_manage_version.py`**

Modify `test_manage_version.py` to ensure `manage_version.py` does not include `default_config.xml System/LastVersion` in its target list, protecting the factory default setting.

```python
def test_version_manager_does_not_override_last_version_in_default_config():
    vm = VersionManager()
    descriptions = [t.description for t in vm.targets]
    assert "default_config.xml System/LastVersion" not in descriptions
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_manage_version.py -k test_version_manager_does_not_override_last_version_in_default_config -v`
Expected: FAIL.

- [ ] **Step 3: Update `default_config.xml` and `scripts/manage_version.py`**

In `src/atbcmder/resources/default_config.xml`:
```xml
  <Item Value="" Key="System/LastVersion"/>
```

In `scripts/manage_version.py`:
Remove the target `default_config.xml System/LastVersion`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src pytest tests/test_manage_version.py -v`
Expected: All tests PASS.

---

### Task 3: `ReleaseNotesDialog` in `src/atbcmder/ui/dialogs.py`

**Files:**
- Modify: `src/atbcmder/ui/dialogs.py`
- Test: `tests/test_release_notes_dialog.py`

**Interfaces:**
- Consumes: `get_incremental_release_notes`, `get_all_release_notes` from `atbcmder.core.version_manager`
- Produces: `ReleaseNotesDialog(parent=None, from_version: str | None = None, target_version: str | None = None)`
- Produces: `WhatsNewDialog = ReleaseNotesDialog` (alias)

- [ ] **Step 1: Write unit tests in `tests/test_release_notes_dialog.py`**

```python
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.dialogs import ReleaseNotesDialog, WhatsNewDialog

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app

def test_release_notes_dialog_initialization(qapp, monkeypatch):
    monkeypatch.setattr(
        "atbcmder.ui.dialogs.get_incremental_release_notes",
        lambda from_version=None, target_version=None: "## 1.5.0\n- Test Feature"
    )
    monkeypatch.setattr(
        "atbcmder.ui.dialogs.get_all_release_notes",
        lambda: "## 1.5.0\n- Test Feature\n## 1.4.9\n- Old Feature"
    )

    dlg = ReleaseNotesDialog(from_version="1.4.9", target_version="1.5.0")
    assert dlg.windowTitle() != ""
    assert "Test Feature" in dlg.browser.toPlainText()
    assert not dlg.is_showing_all
    
    # Toggle to full history
    dlg.toggle_history_mode()
    assert dlg.is_showing_all
    assert "Old Feature" in dlg.browser.toPlainText()
    
    # Toggle back to incremental
    dlg.toggle_history_mode()
    assert not dlg.is_showing_all
    assert "Old Feature" not in dlg.browser.toPlainText()

def test_whats_new_dialog_alias(qapp):
    assert WhatsNewDialog is ReleaseNotesDialog
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_release_notes_dialog.py -v`
Expected: FAIL (missing methods or properties).

- [ ] **Step 3: Implement `ReleaseNotesDialog` in `src/atbcmder/ui/dialogs.py`**

```python
class ReleaseNotesDialog(QDialog):
    """Dialog displaying release notes on fresh install, upgrade, or via Help menu."""
    def __init__(self, parent=None, from_version: str | None = None, target_version: str | None = None) -> None:
        super().__init__(parent)
        self._from_version = from_version
        self._target_version = target_version or __version__
        self.is_showing_all = False
        
        self.resize(580, 500)
        self.setMinimumSize(460, 360)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        
        # Header layout
        header_layout = QHBoxLayout()
        header_layout.setSpacing(14)
        
        self.icon_label = QLabel(self)
        app_icon = get_app_icon()
        if not app_icon.isNull():
            self.icon_label.setPixmap(app_icon.pixmap(48, 48))
        header_layout.addWidget(self.icon_label)
        
        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(2)
        self.title_label = QLabel(self)
        self.title_label.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.subtitle_label = QLabel(self)
        self.subtitle_label.setStyleSheet("color: gray; font-size: 12px;")
        title_vbox.addWidget(self.title_label)
        title_vbox.addWidget(self.subtitle_label)
        header_layout.addLayout(title_vbox)
        header_layout.addStretch()
        
        layout.addLayout(header_layout)
        
        # Text Browser for Markdown
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet("QTextBrowser { font-size: 13px; line-height: 1.4; }")
        layout.addWidget(self.browser)
        
        # Button bar
        btn_layout = QHBoxLayout()
        self.toggle_btn = QPushButton(self)
        self.toggle_btn.clicked.connect(self.toggle_history_mode)
        btn_layout.addWidget(self.toggle_btn)
        btn_layout.addStretch()
        
        self.ok_btn = QPushButton(tr("OK"), self)
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self.ok_btn)
        
        layout.addLayout(btn_layout)
        
        self._update_content()
        self.retranslate_ui()

    def toggle_history_mode(self) -> None:
        self.is_showing_all = not self.is_showing_all
        self._update_content()
        self._update_toggle_btn_text()

    def _update_content(self) -> None:
        if self.is_showing_all:
            notes = get_all_release_notes()
        else:
            notes = get_incremental_release_notes(self._from_version, self._target_version)
        if not notes:
            notes = tr("No release notes found.")
        self.browser.setMarkdown(notes)

    def _update_toggle_btn_text(self) -> None:
        if self.is_showing_all:
            self.toggle_btn.setText(tr("Show Latest Only"))
        else:
            self.toggle_btn.setText(tr("View Full Changelog"))

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("What's New in ATBCmder"))
        self.title_label.setText(f"{tr('ATBCmder')} v{self._target_version}")
        if self._from_version:
            self.subtitle_label.setText(tr("Upgraded from v{0}").format(self._from_version))
        else:
            self.subtitle_label.setText(tr("Welcome! Here are the latest features and improvements:"))
        self.ok_btn.setText(tr("OK"))
        self._update_toggle_btn_text()

WhatsNewDialog = ReleaseNotesDialog
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src pytest tests/test_release_notes_dialog.py -v`
Expected: All tests PASS.

---

### Task 4: Main Window Startup Check & Menu Integration

**Files:**
- Modify: `src/atbcmder/ui/main_window.py:631-640`
- Modify: `tests/test_main_window.py:75-112`
- Create: `tests/test_release_notes_startup.py`

**Interfaces:**
- Modifies: `MainWindow._check_for_updates_on_startup()`
- Modifies: `MainWindow._show_release_notes(from_version=None)`
- Connects Help Menu action `Release Notes` to `_show_release_notes()`.

- [ ] **Step 1: Write integration tests in `tests/test_release_notes_startup.py`**

```python
import pytest
from unittest.mock import patch, MagicMock
from atbcmder import __version__

def test_startup_clean_install_triggers_dialog(main_win):
    with patch.object(main_win._cfg, 'get', return_value="") as mock_get, \
         patch.object(main_win._cfg, 'set') as mock_set, \
         patch.object(main_win._cfg, 'save') as mock_save, \
         patch('PySide6.QtCore.QTimer.singleShot') as mock_timer:
        
        main_win._check_for_updates_on_startup()
        
        mock_get.assert_called_with("System/LastVersion", "")
        mock_set.assert_called_with("System/LastVersion", __version__)
        mock_save.assert_called_once()
        mock_timer.assert_called_once()

def test_startup_upgrade_triggers_dialog(main_win):
    with patch.object(main_win._cfg, 'get', return_value="1.4.0") as mock_get, \
         patch.object(main_win._cfg, 'set') as mock_set, \
         patch.object(main_win._cfg, 'save') as mock_save, \
         patch('PySide6.QtCore.QTimer.singleShot') as mock_timer:
        
        main_win._check_for_updates_on_startup()
        
        mock_get.assert_called_with("System/LastVersion", "")
        mock_set.assert_called_with("System/LastVersion", __version__)
        mock_save.assert_called_once()
        mock_timer.assert_called_once()

def test_startup_same_version_does_not_trigger_dialog(main_win):
    with patch.object(main_win._cfg, 'get', return_value=__version__) as mock_get, \
         patch.object(main_win._cfg, 'set') as mock_set, \
         patch.object(main_win._cfg, 'save') as mock_save, \
         patch('PySide6.QtCore.QTimer.singleShot') as mock_timer:
        
        main_win._check_for_updates_on_startup()
        
        mock_get.assert_called_with("System/LastVersion", "")
        mock_set.assert_not_called()
        mock_save.assert_not_called()
        mock_timer.assert_not_called()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_release_notes_startup.py -v`
Expected: FAIL.

- [ ] **Step 3: Update `MainWindow._check_for_updates_on_startup` and `_show_release_notes` in `src/atbcmder/ui/main_window.py`**

```python
    def _check_for_updates_on_startup(self) -> None:
        last_version = self._cfg.get("System/LastVersion", "")
        if not last_version:
            # First run after clean installation
            self._cfg.set("System/LastVersion", __version__)
            self._cfg.save()
            QTimer.singleShot(500, lambda: self._show_release_notes(from_version=None))
        elif last_version != __version__:
            # First run after version upgrade
            self._cfg.set("System/LastVersion", __version__)
            self._cfg.save()
            QTimer.singleShot(500, lambda: self._show_release_notes(from_version=last_version))

        if self._cfg.get("upgrade", "auto_check_on_startup", default=False):
            QTimer.singleShot(3000, self._silent_check_for_updates)

    def _show_release_notes(self, from_version: str | None = None) -> None:
        from .dialogs import ReleaseNotesDialog
        dlg = ReleaseNotesDialog(self, from_version=from_version, target_version=__version__)
        dlg.exec()

    def _show_whats_new(self) -> None:
        self._show_release_notes(from_version=None)
```

- [ ] **Step 4: Run updated tests and existing main window tests**

Run: `PYTHONPATH=src pytest tests/test_release_notes_startup.py tests/test_main_window.py -v`
Expected: All PASS.

---

### Task 5: Full Regression Testing & Polish

**Files:**
- All touched files

- [ ] **Step 1: Run complete test suite**

Run: `PYTHONPATH=src pytest tests/`
Expected: All tests pass.

- [ ] **Step 2: Verify `manage_version.py` dry-run and status**

Run: `PYTHONPATH=src python scripts/manage_version.py --show`
Expected: Status reports clean and consistent.
