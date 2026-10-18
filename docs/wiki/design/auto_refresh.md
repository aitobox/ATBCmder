<!-- Source: docs/superpowers/plans/2026-07-17-auto-refresh-plan.md -->

# Auto Refresh Implementation Plan

> **2026-10-18 复核说明：** 本页保留历史实现步骤，不作为当前性能修复的施工基线。当前默认属性轮询间隔为 30 秒，不是下文早期示例中的 5 秒；当前目录/符号链接快照规则与后台标签策略以 [MEM-QW-01 / MEM-EXP-01](2026-10-17-runtime-memory-optimization-plan.md) 为准。新增回归必须覆盖目录计算大小、链接、失败扫描及双面板可见性；`FileSystemModel` 是 QObject/model，不应沿用下文 `qtbot.addWidget(model)` 的早期测试示例。此说明不表示对应修复已实现。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the Auto Refresh feature allowing configurable refresh triggers and conditions based on the Double Commander original design.

**Architecture:** We will add default configuration values, update the `FileSystemModel` to gate `directoryChanged` events based on settings, introduce a polling timer for attribute changes, hook into the application state to support foreground-only watching, and add a new UI page in the options dialog.

**Tech Stack:** Python 3.12, PySide6 (Qt6), pytest

## Global Constraints

- Must use `typing` hints everywhere.
- Must follow the project's QThread/Qt patterns (signals for communication).
- Must use `PYTHONPATH=src conda run -n ATBCmder python -m pytest` to run tests.
- UI changes must be cross-platform (macOS focus but Qt Fusion style).

---

### Task 1: Configuration Support

**Files:**
- Modify: `src/atbcmder/core/config.py`
- Modify: `tests/test_config.py`

**Interfaces:**
- Produces: `Config().get("auto_refresh", ...)` with defaults.

- [ ] **Step 1: Write the failing test**

```python
# Add to tests/test_config.py
def test_auto_refresh_defaults():
    from atbcmder.core.config import Config
    cfg = Config()
    assert cfg.get("auto_refresh", "watch_file_name_change") is True
    assert cfg.get("auto_refresh", "watch_attributes_change") is True
    assert cfg.get("auto_refresh", "watch_only_foreground") is False
    assert cfg.get("auto_refresh", "watch_exclude_dirs") is False
    assert cfg.get("auto_refresh", "exclude_dirs_list") == ""
    assert cfg.get("auto_refresh", "attr_poll_interval") == 5
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config.py::test_auto_refresh_defaults -v`
Expected: FAIL (KeyError or AssertionError for missing defaults)

- [ ] **Step 3: Write minimal implementation**

```python
# In src/atbcmder/core/config.py, add to _DEFAULTS:
    "auto_refresh": {
        "watch_file_name_change": True,
        "watch_attributes_change": True,
        "watch_only_foreground": False,
        "watch_exclude_dirs": False,
        "exclude_dirs_list": "",
        "attr_poll_interval": 5,
    },
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config.py::test_auto_refresh_defaults -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/config.py tests/test_config.py
git commit -m "feat(config): add auto_refresh defaults"
```

---

### Task 2: FileSystemModel Watcher & Polling Logic

**Files:**
- Modify: `src/atbcmder/core/fs_model.py`
- Create: `tests/test_auto_refresh.py`

**Interfaces:**
- Consumes: `Config().get("auto_refresh", ...)`
- Produces: `FileSystemModel.apply_auto_refresh_config()`, `FileSystemModel.set_app_active(bool)`

- [ ] **Step 1: Write the failing test**

```python
# Create tests/test_auto_refresh.py
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtCore import QTimer

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.config import Config

def test_fs_model_auto_refresh_gating(qtbot, tmp_path):
    # Setup mock config
    cfg = Config()
    cfg.set("auto_refresh", "watch_file_name_change", False)
    
    model = FileSystemModel()
    qtbot.addWidget(model) # Register with qtbot to avoid memory issues
    
    model.navigate_to(str(tmp_path))
    
    # Mock refresh timer to see if it gets started
    with patch.object(model._refresh_timer, 'start') as mock_start:
        model._on_dir_changed(str(tmp_path))
        mock_start.assert_not_called()  # Should not start if gated
        
    cfg.set("auto_refresh", "watch_file_name_change", True)
    cfg.set("auto_refresh", "watch_exclude_dirs", True)
    cfg.set("auto_refresh", "exclude_dirs_list", str(tmp_path))
    model.apply_auto_refresh_config()
    
    with patch.object(model._refresh_timer, 'start') as mock_start:
        model._on_dir_changed(str(tmp_path))
        mock_start.assert_not_called()  # Excluded path

def test_attr_polling_setup(qtbot, tmp_path):
    cfg = Config()
    cfg.set("auto_refresh", "watch_attributes_change", True)
    cfg.set("auto_refresh", "attr_poll_interval", 1)
    
    model = FileSystemModel()
    qtbot.addWidget(model)
    model.navigate_to(str(tmp_path))
    
    assert hasattr(model, '_attr_poll_timer')
    assert model._attr_poll_timer.isActive()
    assert model._attr_poll_timer.interval() == 1000
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_auto_refresh.py -v`
Expected: FAIL (AttributeError for `apply_auto_refresh_config`, `_attr_poll_timer`, or assertion failures)

- [ ] **Step 3: Write minimal implementation**

```python
# In src/atbcmder/core/fs_model.py:
# 1. Add imports:
from .config import Config

# 2. In __init__, add:
        self._app_is_active = True
        self._attr_poll_timer = QTimer(self)
        self._attr_poll_timer.timeout.connect(self._poll_attributes)
        self._last_attr_snapshot: dict[str, tuple[int, int]] = {}
        self.apply_auto_refresh_config()

# 3. Add apply_auto_refresh_config:
    def apply_auto_refresh_config(self) -> None:
        cfg = Config()
        if cfg.get("auto_refresh", "watch_attributes_change"):
            interval = cfg.get("auto_refresh", "attr_poll_interval", default=5)
            self._attr_poll_timer.setInterval(interval * 1000)
            if not self._attr_poll_timer.isActive() and not self._flat_view and os.path.isdir(self._path):
                self._update_attr_snapshot()
                self._attr_poll_timer.start()
        else:
            self._attr_poll_timer.stop()
            
    def set_app_active(self, active: bool) -> None:
        self._app_is_active = active
        cfg = Config()
        if cfg.get("auto_refresh", "watch_only_foreground"):
            if active and cfg.get("auto_refresh", "watch_attributes_change"):
                self._update_attr_snapshot()
                self._attr_poll_timer.start()
                self._do_refresh()
            else:
                self._attr_poll_timer.stop()

# 4. Add polling methods:
    def _update_attr_snapshot(self) -> None:
        self._last_attr_snapshot = {
            e.name: (e.size, e.mtime) for e in self._entries
        }

    def _poll_attributes(self) -> None:
        if self._loading or self._calc_in_progress or self._is_editing:
            return
            
        cfg = Config()
        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            return
            
        if self._is_path_excluded(self._path):
            return

        try:
            changed = False
            current_names = set()
            for entry in os.scandir(self._path):
                current_names.add(entry.name)
                stat = entry.stat()
                size = stat.st_size
                mtime = stat.st_mtime
                
                prev = self._last_attr_snapshot.get(entry.name)
                if not prev or prev[0] != size or prev[1] != mtime:
                    changed = True
                    break
                    
            if not changed and current_names != set(self._last_attr_snapshot.keys()):
                changed = True
                
            if changed:
                self._do_refresh()
            else:
                self._update_attr_snapshot()
        except OSError:
            pass

    def _is_path_excluded(self, path: str) -> bool:
        cfg = Config()
        if not cfg.get("auto_refresh", "watch_exclude_dirs"):
            return False
        excludes = cfg.get("auto_refresh", "exclude_dirs_list", default="").splitlines()
        excludes = [x.strip() for x in excludes if x.strip()]
        for excl in excludes:
            if excl in path: # simple check; real impl should be path prefix check
                return True
        return False

# 5. Update _on_dir_changed:
    def _on_dir_changed(self, path: str) -> None:
        # [existing early returns...]
        
        cfg = Config()
        if not cfg.get("auto_refresh", "watch_file_name_change"):
            return
            
        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            return
            
        if self._is_path_excluded(self._path):
            return
            
        if path == self._path:
            self._refresh_timer.start()

# 6. Update navigate_to (end of method):
    # around line 837, in navigate_to, after self.beginResetModel()...
    # Make sure to update snapshot when navigating:
    # (In navigate_to, we just call self.apply_auto_refresh_config() at the end to restart the timer for the new dir)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_auto_refresh.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_auto_refresh.py
git commit -m "feat(fs): add watcher gating and attribute polling"
```

---

### Task 3: App State Handling in Main Window

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `tests/test_main_window.py`

**Interfaces:**
- Consumes: `QApplication.instance().applicationStateChanged`
- Produces: Calls to `FileSystemModel.set_app_active(bool)`

- [ ] **Step 1: Write the failing test**

```python
# In tests/test_main_window.py
def test_app_state_change_notifies_models(qtbot, main_window):
    from PySide6.QtCore import Qt, QCoreApplication
    
    with patch.object(main_window._left_panel.model, 'set_app_active') as mock_left:
        # Simulate inactive state
        QCoreApplication.instance().applicationStateChanged.emit(Qt.ApplicationState.ApplicationInactive)
        mock_left.assert_called_with(False)
        
        # Simulate active state
        QCoreApplication.instance().applicationStateChanged.emit(Qt.ApplicationState.ApplicationActive)
        mock_left.assert_called_with(True)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window.py::test_app_state_change_notifies_models -v`
Expected: FAIL (assert_called_with fails)

- [ ] **Step 3: Write minimal implementation**

```python
# In src/atbcmder/ui/main_window.py
# 1. In __init__, add:
        QApplication.instance().applicationStateChanged.connect(self._on_app_state_changed)

# 2. Add method:
    def _on_app_state_changed(self, state: Qt.ApplicationState) -> None:
        active = (state == Qt.ApplicationState.ApplicationActive)
        self._left_panel.model.set_app_active(active)
        self._right_panel.model.set_app_active(active)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window.py::test_app_state_change_notifies_models -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_main_window.py
git commit -m "feat(ui): link app state to fs models for auto refresh"
```

---

### Task 4: Options UI Page

**Files:**
- Create: `src/atbcmder/ui/options/page_auto_refresh.py`
- Modify: `src/atbcmder/ui/options/options_dialog.py`
- Modify: `tests/test_options_pages.py`

**Interfaces:**
- Consumes: `Config`
- Produces: Saved config settings and calls `apply_auto_refresh_config`

- [ ] **Step 1: Write the failing test**

```python
# In tests/test_options_pages.py, add a test for AutoRefreshPage
def test_page_auto_refresh(qtbot):
    from atbcmder.ui.options.page_auto_refresh import AutoRefreshPage
    from atbcmder.core.config import Config
    
    cfg = Config()
    cfg.set("auto_refresh", "watch_file_name_change", False)
    
    page = AutoRefreshPage()
    qtbot.addWidget(page)
    
    page.load_settings()
    assert not page.cb_file_name.isChecked()
    
    page.cb_file_name.setChecked(True)
    page.save_settings()
    
    assert cfg.get("auto_refresh", "watch_file_name_change") is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_options_pages.py::test_page_auto_refresh -v`
Expected: FAIL (ModuleNotFoundError for page_auto_refresh)

- [ ] **Step 3: Write minimal implementation**

```python
# Create src/atbcmder/ui/options/page_auto_refresh.py
from PySide6.QtWidgets import (
    QVBoxLayout, QGroupBox, QCheckBox, QLabel, QSpinBox, QHBoxLayout,
    QTextEdit
)
from .base_page import BaseOptionsPage
from ...core.i18n import tr
from ...ui.main_window import MainWindow

class AutoRefreshPage(BaseOptionsPage):
    page_title = "Auto refresh"
    page_category = "General"
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        layout = QVBoxLayout(self)
        
        # Group 1: Refresh file list
        self.gb_enable = QGroupBox(tr("Refresh file list"))
        gb_enable_layout = QVBoxLayout(self.gb_enable)
        
        self.cb_file_name = QCheckBox(tr("When files are created, deleted or renamed"))
        self.cb_attributes = QCheckBox(tr("When size, date or attributes change"))
        
        poll_layout = QHBoxLayout()
        self.lbl_poll = QLabel(tr("Polling interval (seconds):"))
        self.sp_poll = QSpinBox()
        self.sp_poll.setRange(1, 60)
        poll_layout.addWidget(self.lbl_poll)
        poll_layout.addWidget(self.sp_poll)
        poll_layout.addStretch()
        
        gb_enable_layout.addWidget(self.cb_file_name)
        gb_enable_layout.addWidget(self.cb_attributes)
        gb_enable_layout.addLayout(poll_layout)
        
        # Group 2: Disable auto-refresh
        self.gb_disable = QGroupBox(tr("Disable auto-refresh"))
        gb_disable_layout = QVBoxLayout(self.gb_disable)
        
        self.cb_foreground = QCheckBox(tr("When application is in the background"))
        self.cb_exclude = QCheckBox(tr("For the following paths and their subdirectories:"))
        self.txt_exclude = QTextEdit()
        self.txt_exclude.setMaximumHeight(100)
        
        gb_disable_layout.addWidget(self.cb_foreground)
        gb_disable_layout.addWidget(self.cb_exclude)
        gb_disable_layout.addWidget(self.txt_exclude)
        
        layout.addWidget(self.gb_enable)
        layout.addWidget(self.gb_disable)
        layout.addStretch()
        
        # Connections
        self.cb_file_name.toggled.connect(self._on_enable_changed)
        self.cb_attributes.toggled.connect(self._on_enable_changed)
        self.cb_exclude.toggled.connect(self.txt_exclude.setEnabled)
        
        self.cb_file_name.toggled.connect(self.mark_dirty)
        self.cb_attributes.toggled.connect(self.mark_dirty)
        self.sp_poll.valueChanged.connect(self.mark_dirty)
        self.cb_foreground.toggled.connect(self.mark_dirty)
        self.cb_exclude.toggled.connect(self.mark_dirty)
        self.txt_exclude.textChanged.connect(self.mark_dirty)
        
    def _on_enable_changed(self):
        enabled = self.cb_file_name.isChecked() or self.cb_attributes.isChecked()
        self.gb_disable.setEnabled(enabled)

    def load_settings(self):
        self.cb_file_name.setChecked(self._cfg.get("auto_refresh", "watch_file_name_change", default=True))
        self.cb_attributes.setChecked(self._cfg.get("auto_refresh", "watch_attributes_change", default=True))
        self.sp_poll.setValue(self._cfg.get("auto_refresh", "attr_poll_interval", default=5))
        self.cb_foreground.setChecked(self._cfg.get("auto_refresh", "watch_only_foreground", default=False))
        self.cb_exclude.setChecked(self._cfg.get("auto_refresh", "watch_exclude_dirs", default=False))
        self.txt_exclude.setPlainText(self._cfg.get("auto_refresh", "exclude_dirs_list", default=""))
        
        self._on_enable_changed()
        self.txt_exclude.setEnabled(self.cb_exclude.isChecked())
        self.mark_clean()

    def save_settings(self):
        if not self.is_dirty():
            return
            
        self._cfg.set("auto_refresh", "watch_file_name_change", self.cb_file_name.isChecked())
        self._cfg.set("auto_refresh", "watch_attributes_change", self.cb_attributes.isChecked())
        self._cfg.set("auto_refresh", "attr_poll_interval", self.sp_poll.value())
        self._cfg.set("auto_refresh", "watch_only_foreground", self.cb_foreground.isChecked())
        self._cfg.set("auto_refresh", "watch_exclude_dirs", self.cb_exclude.isChecked())
        self._cfg.set("auto_refresh", "exclude_dirs_list", self.txt_exclude.toPlainText())
        
        self.mark_clean()
        
        # Notify active models
        from PySide6.QtWidgets import QApplication
        for w in QApplication.topLevelWidgets():
            if isinstance(w, MainWindow):
                w._left_panel.model.apply_auto_refresh_config()
                w._right_panel.model.apply_auto_refresh_config()
```

```python
# In src/atbcmder/ui/options/options_dialog.py
# 1. Add import:
from .page_auto_refresh import AutoRefreshPage

# 2. In __init__, add it after GeneralPage or FileOperations:
        self._add_page(AutoRefreshPage(self))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_options_pages.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_auto_refresh.py src/atbcmder/ui/options/options_dialog.py tests/test_options_pages.py
git commit -m "feat(ui): add auto refresh options page"
```


---

<!-- Source: docs/superpowers/specs/2026-07-17-auto-refresh-design.md -->

# Auto Refresh Design

## Overview
Implement the "Auto Refresh" feature in ATBCmder to match the behavior of the original Double Commander. This feature allows users to configure under what conditions the file list should automatically refresh, providing finer control over performance and responsiveness.

## Requirements
1. **Configurable triggers:**
   - Option to refresh when files are created, deleted, or renamed (default: enabled).
   - Option to refresh when file size, date, or attributes change (default: enabled).
2. **Configurable conditions:**
   - Option to disable auto-refresh when the application is in the background (default: disabled).
   - Option to exclude specific paths and their subdirectories from auto-refresh (default: disabled).
3. **Settings UI:**
   - A new settings page in the Options dialog to configure the above.
4. **Attribute polling:**
   - Since Qt's `QFileSystemWatcher` cannot efficiently monitor attributes of all files in a directory, attribute changes will be detected via periodic polling (default interval: 5 seconds). The polling interval should be configurable in the UI.

## Architecture & Data Flow

### 1. Configuration (Config)
Add a new `auto_refresh` section to `_DEFAULTS` in `config.py`:
```python
"auto_refresh": {
    "watch_file_name_change": True,
    "watch_attributes_change": True,
    "watch_only_foreground": False,
    "watch_exclude_dirs": False,
    "exclude_dirs_list": "",
    "attr_poll_interval": 5,
}
```

### 2. FileSystemModel (fs_model.py)
Update `FileSystemModel` to respect the configuration:
- **`_on_dir_changed` modifications:**
  - Return early if `watch_file_name_change` is False.
  - Return early if `watch_only_foreground` is True and the application is inactive.
  - Return early if `watch_exclude_dirs` is True and the current path matches an excluded directory.
- **Attribute Polling:**
  - Add a `QTimer` (`_attr_poll_timer`) that triggers every `attr_poll_interval` seconds when `watch_attributes_change` is enabled.
  - The timer's callback will snapshot the `mtime` and `size` of files in the current directory and trigger `_do_refresh()` if changes are detected.
  - The timer should be paused when the application is in the background (if `watch_only_foreground` is true) or when the current path is excluded.
- **Dynamic Updates:**
  - Add `apply_auto_refresh_config()` to update timers and watcher state when settings change.

### 3. Application State Handling (main_window.py)
- Connect to `QApplication.instance().applicationStateChanged`.
- When the state becomes `Qt.ApplicationState.ApplicationInactive`, notify the active models to pause background refresh activities if `watch_only_foreground` is enabled.
- When the state becomes `Qt.ApplicationState.ApplicationActive`, notify the models to resume and perform an immediate refresh.

### 4. Settings UI (ui/options/page_auto_refresh.py)
Create a new settings page `PageAutoRefresh` mirroring the original UI:
- Group 1: Refresh triggers (Filename changes, Attribute changes + Polling interval spinbox).
- Group 2: Disable conditions (Background app, Excluded paths text input).
- Add the page to `options_dialog.py`.

## Testing
- **Unit Tests:** Add `tests/test_auto_refresh.py` to verify config loading, `_on_dir_changed` gating logic, and excluded path matching.
- **Manual Verification:** Verify that the UI reflects the settings, changing settings takes effect immediately, and attribute polling detects file modifications.


---

