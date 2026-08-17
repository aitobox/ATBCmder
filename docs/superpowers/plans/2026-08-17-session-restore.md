# Session Restore Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Save and restore the full UI session state (tabs, view modes, sort, window geometry) to/from atbcmder_session.xml, triggered by Config->Save Position and on window close, restored on startup.

**Architecture:** A new SessionManager module handles pure XML serialization of SessionState/PanelState/TabState dataclasses. FilePanel and FilePanelTab gain collect/restore methods. MainWindow wires them into cmd_ConfigSavePos, closeEvent, and __init__. Config gains zip export/import methods.

**Tech Stack:** Python 3.12+, PySide6, xml.etree.ElementTree (stdlib), pytest, conda env ATBCmder

## Global Constraints

- Python 3.12+ type hints on all functions
- All user-facing strings wrapped with tr() for i18n
- Run commands: PYTHONPATH=src conda run -n ATBCmder python -m pytest
- No new 3rd-party dependencies
- Atomic XML writes (tmp + os.replace + chmod 600) matching existing Config pattern
- Graceful fallback to home dir for missing/inaccessible paths

---

### Task 1: SessionManager core (session_manager.py)

**Files:**
- Create: `src/atbcmder/core/session_manager.py`
- Create: `tests/test_session_manager.py`

**Interfaces:**
- Produces: `TabState`, `PanelState`, `SessionState` dataclasses.
- Produces: `SessionManager.save(state: SessionState) -> None`
- Produces: `SessionManager.load() -> SessionState | None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_session_manager.py
import pytest
from pathlib import Path
from atbcmder.core.session_manager import SessionState, PanelState, TabState, SessionManager

def test_session_serialization(tmp_path):
    test_file = tmp_path / "test_session.xml"
    SessionManager.SESSION_FILE = test_file
    
    state = SessionState(
        window_x=10, window_y=20, window_width=800, window_height=600,
        maximized=False, splitter_ratio=0.5,
        left=PanelState(tabs=[TabState("/tmp", "brief", 0, "asc")], active_tab=0),
        right=PanelState(tabs=[TabState("/var", "normal", 1, "desc")], active_tab=0)
    )
    SessionManager.save(state)
    
    assert test_file.exists()
    
    loaded = SessionManager.load()
    assert loaded is not None
    assert loaded.window_x == 10
    assert loaded.left.tabs[0].path == "/tmp"
    assert loaded.left.tabs[0].view_mode == "brief"
    assert loaded.right.tabs[0].sort_order == "desc"
    
def test_load_missing_file(tmp_path):
    SessionManager.SESSION_FILE = tmp_path / "missing.xml"
    assert SessionManager.load() is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_session_manager.py -v`
Expected: FAIL with ModuleNotFoundError or ImportError because `session_manager` is not created yet.

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/core/session_manager.py
import xml.etree.ElementTree as ET
import os
from pathlib import Path
from dataclasses import dataclass
from typing import Optional
import logging

from atbcmder.core.config import config_directory

logger = logging.getLogger(__name__)

@dataclass
class TabState:
    path: str
    view_mode: str
    sort_col: int
    sort_order: str

@dataclass
class PanelState:
    tabs: list[TabState]
    active_tab: int

@dataclass
class SessionState:
    window_x: Optional[int]
    window_y: Optional[int]
    window_width: int
    window_height: int
    maximized: bool
    splitter_ratio: float
    left: PanelState
    right: PanelState

class SessionManager:
    SESSION_FILE = config_directory() / "atbcmder_session.xml"

    @classmethod
    def save(cls, state: SessionState) -> None:
        root = ET.Element("SESSION", app_version="1.0.0")
        
        win = ET.SubElement(root, "window")
        if state.window_x is not None:
            ET.SubElement(win, "x").text = str(state.window_x)
        if state.window_y is not None:
            ET.SubElement(win, "y").text = str(state.window_y)
        ET.SubElement(win, "width").text = str(state.window_width)
        ET.SubElement(win, "height").text = str(state.window_height)
        ET.SubElement(win, "maximized").text = str(state.maximized).lower()
        ET.SubElement(win, "splitter_ratio").text = str(state.splitter_ratio)

        for side, panel_state in [("left", state.left), ("right", state.right)]:
            panel_elem = ET.SubElement(root, side, active_tab=str(panel_state.active_tab))
            for tab in panel_state.tabs:
                tab_elem = ET.SubElement(panel_elem, "tab")
                ET.SubElement(tab_elem, "path").text = tab.path
                ET.SubElement(tab_elem, "view_mode").text = tab.view_mode
                ET.SubElement(tab_elem, "sort_col").text = str(tab.sort_col)
                ET.SubElement(tab_elem, "sort_order").text = tab.sort_order

        temp_path = cls.SESSION_FILE.with_suffix(".tmp")
        try:
            with open(temp_path, "wb") as f:
                os.chmod(temp_path, 0o600)
                ET.ElementTree(root).write(f, encoding="utf-8", xml_declaration=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, cls.SESSION_FILE)
        except Exception as e:
            logger.warning("Failed to write session file: %s", e)

    @classmethod
    def load(cls) -> Optional[SessionState]:
        if not cls.SESSION_FILE.exists():
            return None
        
        try:
            tree = ET.parse(cls.SESSION_FILE)
            root = tree.getroot()
            
            win = root.find("window")
            if win is None:
                return None
            
            x_elem = win.find("x")
            y_elem = win.find("y")
            window_x = int(x_elem.text) if x_elem is not None and x_elem.text else None
            window_y = int(y_elem.text) if y_elem is not None and y_elem.text else None
            
            window_width = int(win.findtext("width", "1200"))
            window_height = int(win.findtext("height", "800"))
            maximized = win.findtext("maximized", "false").lower() == "true"
            splitter_ratio = float(win.findtext("splitter_ratio", "0.5"))
            
            panels = {}
            for side in ["left", "right"]:
                panel_elem = root.find(side)
                if panel_elem is None:
                    return None
                
                active_tab = int(panel_elem.get("active_tab", "0"))
                tabs = []
                for tab_elem in panel_elem.findall("tab"):
                    path = tab_elem.findtext("path", str(Path.home()))
                    if not path.startswith("vfs://") and not os.path.exists(path):
                        path = str(Path.home())
                    view_mode = tab_elem.findtext("view_mode", "normal")
                    sort_col = int(tab_elem.findtext("sort_col", "0"))
                    sort_order = tab_elem.findtext("sort_order", "asc")
                    tabs.append(TabState(path, view_mode, sort_col, sort_order))
                
                if not tabs:
                    tabs.append(TabState(str(Path.home()), "normal", 0, "asc"))
                if active_tab < 0 or active_tab >= len(tabs):
                    active_tab = 0
                    
                panels[side] = PanelState(tabs, active_tab)
            
            return SessionState(
                window_x, window_y, window_width, window_height, maximized, splitter_ratio,
                panels["left"], panels["right"]
            )
        except Exception as e:
            logger.warning("Failed to load session file: %s", e)
            return None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_session_manager.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_session_manager.py src/atbcmder/core/session_manager.py
git commit -m "feat: core SessionManager logic for session state serialization"
```

---

### Task 2: Config zip export/import (config.py)

**Files:**
- Modify: `src/atbcmder/core/config.py`
- Create: `tests/test_config_zip.py`

**Interfaces:**
- Produces: `Config.export_all_to_zip(self, zip_path: str | Path) -> None`
- Produces: `Config.import_all_from_zip(self, zip_path: str | Path) -> None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config_zip.py
import pytest
from pathlib import Path
import zipfile
from atbcmder.core.config import Config, _CONFIG_DIR

def test_zip_export_import(tmp_path, monkeypatch):
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    
    cfg = Config()
    
    # Create fake files
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>")
    (test_config_dir / "atbcmder_session.xml").write_text("<SESSION></SESSION>")
    
    zip_file = tmp_path / "backup.zip"
    cfg.export_all_to_zip(zip_file)
    
    assert zip_file.exists()
    
    # Check contents
    with zipfile.ZipFile(zip_file, "r") as zf:
        names = zf.namelist()
        assert "atbcmder.xml" in names
        assert "atbcmder_session.xml" in names
        
    # Clear and import
    (test_config_dir / "atbcmder_session.xml").unlink()
    
    cfg.import_all_from_zip(zip_file)
    assert (test_config_dir / "atbcmder_session.xml").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_zip.py -v`
Expected: FAIL because `export_all_to_zip` is not defined or raises NotImplementedError.

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/core/config.py` to add `export_all_to_zip` and `import_all_from_zip`.

```python
# Insert after `import_from` in src/atbcmder/core/config.py
    def export_all_to_zip(self, zip_path: str | Path) -> None:
        """Export all XML configuration files to a ZIP archive."""
        import zipfile
        self.save()
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for xml_file in _CONFIG_DIR.glob("*.xml"):
                zf.write(xml_file, xml_file.name)

    def import_all_from_zip(self, zip_path: str | Path) -> None:
        """Import all configuration files from a ZIP archive and reload."""
        import zipfile
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                if name.endswith(".xml") and not "/" in name:
                    zf.extract(name, path=_CONFIG_DIR)
        self.load()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_zip.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_config_zip.py src/atbcmder/core/config.py
git commit -m "feat: implement export_all_to_zip and import_all_from_zip in Config"
```

---

### Task 3: FilePanelTab state collection/restore (file_panel.py)

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`

**Interfaces:**
- Consumes: `TabState`, `PanelState` from `session_manager.py`
- Produces: `FilePanelTab.collect_tab_state() -> TabState`
- Produces: `FilePanelTab.restore_tab_state(state: TabState) -> None`
- Produces: `FilePanel.collect_state() -> PanelState`
- Produces: `FilePanel.restore_state(state: PanelState) -> None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_file_panel_session.py
import pytest
from atbcmder.ui.file_panel import FilePanel
from atbcmder.core.session_manager import TabState, PanelState
from PySide6.QtCore import Qt

def test_file_panel_state_collection(qtbot):
    panel = FilePanel("/tmp", None)
    # wait for layout/init
    qtbot.wait(100)
    
    panel.add_tab("/var")
    panel.tabs[1].set_brief_view(True)
    panel.tab_widget.setCurrentIndex(1)
    
    state = panel.collect_state()
    assert state.active_tab == 1
    assert len(state.tabs) == 2
    assert state.tabs[1].view_mode == "brief"
    
def test_file_panel_state_restore(qtbot):
    panel = FilePanel("/tmp", None)
    qtbot.wait(100)
    
    state = PanelState(
        tabs=[
            TabState("/usr", "thumbnail", 0, "asc"),
            TabState("/etc", "normal", 1, "desc")
        ],
        active_tab=1
    )
    
    panel.restore_state(state)
    assert len(panel.tabs) == 2
    assert panel.tabs[0].model._thumbnail_mode is True
    assert panel.tabs[1].model._sort_col == 1
    assert panel.tab_widget.currentIndex() == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel_session.py -v`
Expected: FAIL because `collect_state` is not defined on `FilePanel`.

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/ui/file_panel.py`. Add imports at top:
```python
from atbcmder.core.session_manager import TabState, PanelState
```

Add to `FilePanelTab` (e.g. after `set_flat_view`):
```python
    def collect_tab_state(self) -> TabState:
        model = getattr(self, "model", None)
        view_mode = "normal"
        if getattr(model, '_thumbnail_mode', False):
            view_mode = "thumbnail"
        elif getattr(model, '_flat_view', False):
            view_mode = "flat"
        elif getattr(self.table_view, '_brief_view', False):
            view_mode = "brief"
            
        sort_col = model._sort_col if model else 0
        sort_order = "desc" if (model and model._sort_order == Qt.SortOrder.DescendingOrder) else "asc"
        
        return TabState(
            path=model.current_path if model else str(Path.home()),
            view_mode=view_mode,
            sort_col=sort_col,
            sort_order=sort_order
        )
        
    def restore_tab_state(self, state: TabState) -> None:
        if state.view_mode == "brief":
            self.set_brief_view(True)
        elif state.view_mode == "thumbnail":
            self.set_thumbnail_view(True)
        elif state.view_mode == "flat":
            self.set_flat_view(True)
            
        order = Qt.SortOrder.DescendingOrder if state.sort_order == "desc" else Qt.SortOrder.AscendingOrder
        if getattr(self, "model", None):
            self.model.sort(state.sort_col, order)
```

Add to `FilePanel` (e.g. after `close_tab`):
```python
    def collect_state(self) -> PanelState:
        tabs_state = [tab.collect_tab_state() for tab in self.tabs]
        idx = self.tab_widget.currentIndex()
        if idx < 0: idx = 0
        return PanelState(tabs=tabs_state, active_tab=idx)
        
    def restore_state(self, state: PanelState) -> None:
        # Close extra tabs, keeping at least 1 to avoid destruction
        while len(self.tabs) > 1:
            self.close_tab(len(self.tabs) - 1)
            
        if not state.tabs:
            return
            
        # First tab is already open, navigate it
        first_state = state.tabs[0]
        self.tabs[0].model.navigate_to(first_state.path)
        self.tabs[0].restore_tab_state(first_state)
        
        # Add remaining tabs
        for tab_state in state.tabs[1:]:
            self.add_tab(tab_state.path)
            self.tabs[-1].restore_tab_state(tab_state)
            
        # Set active tab
        if 0 <= state.active_tab < len(self.tabs):
            self.tab_widget.setCurrentIndex(state.active_tab)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel_session.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_file_panel_session.py src/atbcmder/ui/file_panel.py
git commit -m "feat: add collect/restore state methods to FilePanel and FilePanelTab"
```

---

### Task 4: MainWindow integration (main_window.py)

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `SessionManager`, `SessionState`

- [ ] **Step 1: Write minimal implementation**

Modify `src/atbcmder/ui/main_window.py`. 
Add import at top:
```python
from ..core.session_manager import SessionManager, SessionState
```

Add private method `_collect_session_state`:
```python
    def _collect_session_state(self) -> SessionState:
        geo = self.normalGeometry() if self.isMaximized() else self.geometry()
        ratio = 0.5
        if hasattr(self, 'splitter'):
            sizes = self.splitter.sizes()
            if sum(sizes) > 0:
                ratio = sizes[0] / sum(sizes)
        elif hasattr(self, 'middle_toolbar_bar'):
            ratio = self.middle_toolbar_bar.get_ratio()
            
        return SessionState(
            window_x=geo.x(), window_y=geo.y(),
            window_width=geo.width(), window_height=geo.height(),
            maximized=self.isMaximized(),
            splitter_ratio=ratio,
            left=self.left_panel.collect_state(),
            right=self.right_panel.collect_state()
        )
```

Modify `cmd_ConfigSavePos(self)`:
```python
    def cmd_ConfigSavePos(self) -> None:
        """Save current window position and panel sizes to config."""
        self._cfg.set("MainWindow", "x", self.x())
        self._cfg.set("MainWindow", "y", self.y())
        self._cfg.set("MainWindow", "width", self.width())
        self._cfg.set("MainWindow", "height", self.height())
        if hasattr(self, 'splitter'):
            self._cfg.set("MainWindow", "splitter", self.splitter.sizes())
        self._cfg.save()
        
        # New session logic
        try:
            state = self._collect_session_state()
            SessionManager.save(state)
            self._show_panel_message(tr("Window position and session saved"), 3000)
        except Exception as e:
            logger.warning("Failed to save session state: %s", e)
```

Modify `closeEvent(self, event)`:
Insert this code block **just after `self._cfg.save()`** (around line 5899):
```python
        try:
            state = self._collect_session_state()
            SessionManager.save(state)
        except Exception as e:
            logger.warning("Failed to save session state on close: %s", e)
```

Modify `__init__(self)`:
Insert this code block **just after `self._set_splitter_cursor()`** (or where UI initialization finishes, around line 330):
```python
        # Restore full session if available
        try:
            session = SessionManager.load()
            if session:
                if session.left.tabs:
                    self.left_panel.restore_state(session.left)
                if session.right.tabs:
                    self.right_panel.restore_state(session.right)
                
                if session.window_x is not None and session.window_y is not None:
                    self.move(session.window_x, session.window_y)
                
                if session.window_width > 0 and session.window_height > 0:
                    self.resize(session.window_width, session.window_height)
                
                if session.maximized:
                    self.showMaximized()
                    
                if hasattr(self, 'splitter'):
                    total_size = self.height() if self._horizontal_mode else self.width()
                    r = session.splitter_ratio
                    self.splitter.setSizes([int(total_size * r), int(total_size * (1 - r))])
                elif hasattr(self, 'middle_toolbar_bar'):
                    self.middle_toolbar_bar.set_ratio(session.splitter_ratio)
        except Exception as e:
            logger.warning("Failed to restore session state: %s", e)
```

- [ ] **Step 2: Run application tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v`
Expected: PASS (all tests pass)

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/ui/main_window.py
git commit -m "feat: integrate session load and save into MainWindow startup, close, and save command"
```

## Self-Review

1. Spec coverage: The spec demands full UI state save to XML, restoring on startup, and integration into export/import. Tasks cover all of these.
2. Placeholder scan: Checked. Complete implementations provided for tests and code changes.
3. Type consistency: Uses `TabState`, `PanelState`, `SessionState` consistently across modules. Method signatures match.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-08-17-session-restore.md`. Two execution options:

1. **Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration
2. **Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
