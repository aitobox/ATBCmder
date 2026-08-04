# Minimize to System Tray & Show/Hide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add "minimize to system tray" feature with setting checkbox in General preferences, window state change interception, system tray icon context menu (Show Main Window, Hide Main Window, Exit), click interactions, and full i18n translation support.

**Architecture:** Extend `Config` with `ui.minimize_to_tray` setting. Add `QCheckBox` to `GeneralPage` options UI. Instantiate `QSystemTrayIcon` in `MainWindow` with `QMenu` context menu, intercept `WindowStateChange` to `hide()` the window when minimized if setting is active, and update i18n strings in `retranslate_ui()`.

**Tech Stack:** Python 3.12, PySide6 (Qt6), `gettext` for i18n, `pytest`.

## Global Constraints

- Python 3.12+ type hints on all signatures.
- Use `tr()` from `atbcmder.core.i18n` for all user-visible strings.
- All Qt UI logic on main thread, non-blocking.
- Maintain compatibility with `atbcmder.xml` config schema.

---

### Task 1: Update Config Defaults for `minimize_to_tray`

**Files:**
- Modify: `src/atbcmder/core/config.py:147-156`
- Test: `tests/test_config_tray.py`

**Interfaces:**
- Produces: `Config().get("ui", "minimize_to_tray", default=False) -> bool`

- [ ] **Step 1: Write the failing test**

Create `tests/test_config_tray.py`:
```python
from atbcmder.core.config import Config

def test_config_minimize_to_tray_default():
    cfg = Config()
    assert cfg.get("ui", "minimize_to_tray", default=False) is False

def test_config_minimize_to_tray_set():
    cfg = Config()
    cfg.set("ui", "minimize_to_tray", True)
    assert cfg.get("ui", "minimize_to_tray") is True
    cfg.set("ui", "minimize_to_tray", False)
```

- [ ] **Step 2: Run test to verify it fails or passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_tray.py -v`

- [ ] **Step 3: Update `_DEFAULTS["ui"]` in config.py**

In `src/atbcmder/core/config.py`, add `"minimize_to_tray": False` into `_DEFAULTS["ui"]`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_tray.py -v`
Expected: PASS

---

### Task 2: Update Preferences UI in `GeneralPage`

**Files:**
- Modify: `src/atbcmder/ui/options/page_general.py:51-122`
- Test: `tests/test_options_general_tray.py`

**Interfaces:**
- Consumes: `Config().get("ui", "minimize_to_tray")`, `Config().set("ui", "minimize_to_tray", bool)`
- Produces: Checkbox UI element `minimize_to_tray_cb` in `GeneralPage`

- [ ] **Step 1: Write failing UI test**

Create `tests/test_options_general_tray.py`:
```python
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.core.config import Config

def test_general_page_tray_checkbox(qtbot):
    app = QApplication.instance() or QApplication([])
    page = GeneralPage()
    qtbot.addWidget(page)
    
    assert hasattr(page, "minimize_to_tray_cb")
    assert page.minimize_to_tray_cb.text() != ""
    
    page.minimize_to_tray_cb.setChecked(True)
    page.save_settings()
    assert Config().get("ui", "minimize_to_tray") is True
    
    page.minimize_to_tray_cb.setChecked(False)
    page.save_settings()
    assert Config().get("ui", "minimize_to_tray") is False
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_options_general_tray.py -v`
Expected: FAIL with `AttributeError: 'GeneralPage' object has no attribute 'minimize_to_tray_cb'`

- [ ] **Step 3: Implement `minimize_to_tray_cb` in `GeneralPage`**

In `src/atbcmder/ui/options/page_general.py`:
1. In `_init_ui()` inside `self._ui_box`:
   ```python
   self.minimize_to_tray_cb = QCheckBox(self._ui_box)
   ui_layout.addRow(self.minimize_to_tray_cb)
   ```
2. In `retranslate_ui()`:
   ```python
   self.minimize_to_tray_cb.setText(tr("Minimize to system tray"))
   ```
3. In `load_settings()`:
   ```python
   self.minimize_to_tray_cb.setChecked(self._cfg.get("ui", "minimize_to_tray", default=False))
   ```
4. In `save_settings()`:
   ```python
   self._cfg.set("ui", "minimize_to_tray", self.minimize_to_tray_cb.isChecked())
   ```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_options_general_tray.py -v`
Expected: PASS

---

### Task 3: Implement System Tray Icon & Window Interception in `MainWindow`

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_main_window_tray.py`

**Interfaces:**
- Consumes: `Config().get("ui", "minimize_to_tray")`
- Produces: `MainWindow.tray_icon`, `MainWindow._update_tray_visibility()`, `MainWindow.changeEvent()` minimize handling

- [ ] **Step 1: Write test for MainWindow system tray logic**

Create `tests/test_main_window_tray.py`:
```python
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QEvent
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.config import Config

def test_main_window_tray_initialization(qtbot):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)
    
    assert hasattr(win, "tray_icon")
    assert win.tray_icon is not None
    assert win.tray_menu is not None
    assert hasattr(win, "action_tray_restore")
    assert hasattr(win, "action_tray_hide")
    assert hasattr(win, "action_tray_exit")

def test_main_window_tray_visibility_toggle(qtbot):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)
    
    Config().set("ui", "minimize_to_tray", True)
    win._update_tray_visibility()
    # verify tray_icon visibility logic
    
    Config().set("ui", "minimize_to_tray", False)
    win._update_tray_visibility()
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window_tray.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'tray_icon'`

- [ ] **Step 3: Implement System Tray in `MainWindow`**

In `src/atbcmder/ui/main_window.py`:
1. In `__init__`, call `self._init_system_tray()`
2. Implement `_init_system_tray(self) -> None`:
   ```python
   from PySide6.QtWidgets import QSystemTrayIcon
   
   self.tray_icon = QSystemTrayIcon(self.windowIcon(), self)
   self.tray_menu = QMenu(self)
   
   self.action_tray_restore = self.tray_menu.addAction(tr("Show Main Window"))
   self.action_tray_restore.triggered.connect(self.restore_or_activate_window)
   
   self.action_tray_hide = self.tray_menu.addAction(tr("Hide Main Window"))
   self.action_tray_hide.triggered.connect(self.hide)
   
   self.tray_menu.addSeparator()
   
   self.action_tray_exit = self.tray_menu.addAction(tr("Exit"))
   self.action_tray_exit.triggered.connect(self.close)
   
   self.tray_icon.setContextMenu(self.tray_menu)
   self.tray_icon.activated.connect(self._on_tray_icon_activated)
   
   self._update_tray_visibility()
   ```
3. Implement `_on_tray_icon_activated(self, reason)`:
   ```python
   if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
       if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
           self.hide()
       else:
           self.restore_or_activate_window()
   ```
4. Implement `restore_or_activate_window(self) -> None`:
   ```python
   self.showNormal()
   self.activateWindow()
   self.raise_()
   ```
5. Implement `_update_tray_visibility(self) -> None`:
   ```python
   if QSystemTrayIcon.isSystemTrayAvailable():
       if Config().get("ui", "minimize_to_tray", default=False):
           self.tray_icon.show()
       else:
           self.tray_icon.hide()
   ```
6. Override `changeEvent(self, event: QEvent) -> None`:
   ```python
   if event.type() == QEvent.Type.WindowStateChange:
       if self.isMinimized() and Config().get("ui", "minimize_to_tray", default=False):
           QTimer.singleShot(0, self.hide)
   super().changeEvent(event)
   ```
7. In `retranslate_ui(self) -> None`, add:
   ```python
   if hasattr(self, "tray_icon") and self.tray_icon:
       self.tray_icon.setToolTip(tr("ATBCmder"))
       self.action_tray_restore.setText(tr("Show Main Window"))
       self.action_tray_hide.setText(tr("Hide Main Window"))
       self.action_tray_exit.setText(tr("Exit"))
   ```
8. In `OptionsDialog` save handling in `main_window.py`, call `self._update_tray_visibility()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window_tray.py -v`
Expected: PASS

---

### Task 4: Add i18n Translations & Compile `.mo` Files

**Files:**
- Modify: `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`
- Modify: `src/atbcmder/locale/de/LC_MESSAGES/atbcmder.po`
- Modify: `src/atbcmder/locale/es/LC_MESSAGES/atbcmder.po`
- Generate: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo`
- Test: `tests/test_i18n_tray.py`

- [ ] **Step 1: Write test verifying translations for tray strings**

Create `tests/test_i18n_tray.py`:
```python
from atbcmder.core import i18n
from atbcmder.core.i18n import tr

def test_tray_translations_zh_CN():
    i18n.change_language("zh_CN")
    assert tr("Minimize to system tray") == "最小化自动隐藏到托盘"
    assert tr("Show Main Window") == "打开主界面"
    assert tr("Hide Main Window") == "隐藏主界面"
    assert tr("Exit") == "退出"
    i18n.change_language("en")
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_i18n_tray.py -v`
Expected: FAIL (returns untranslated English strings)

- [ ] **Step 3: Add msgid/msgstr entries to `atbcmder.po` files and compile to `.mo`**

In `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`:
```po
msgid "Minimize to system tray"
msgstr "最小化自动隐藏到托盘"

msgid "Show Main Window"
msgstr "打开主界面"

msgid "Hide Main Window"
msgstr "隐藏主界面"
```
(Note: `Exit` -> `退出` already exists or add if missing).

Compile `.po` to `.mo` using Python `gettext` / `msgfmt`:
```bash
python -c "import msgfmt; msgfmt.make('src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po', 'src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.mo')"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_i18n_tray.py -v`
Expected: PASS

---

### Task 5: Full Test Suite Verification

- [ ] **Step 1: Run all project unit tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests pass.
