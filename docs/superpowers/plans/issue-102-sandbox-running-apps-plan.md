# Implementation Plan: Issue #102 — Sandbox Running Applications View

**Spec:** `docs/superpowers/specs/issue-102-sandbox-running-apps-spec.md`  
**Branch:** `agent/issue-102-sandbox-running-apps`  

---

## Task 1: Write Tests First (TDD Red Phase)

**File:** `tests/test_system_status_panel.py`

Add the following test cases (they will fail until implementation is complete):

1. `test_sandbox_mode_shows_running_apps_card` — patch `is_sandboxed()` → True; assert `apps_section` exists and `proc_section` absent
2. `test_sandbox_mode_no_proc_section_in_ui` — patch sandbox=True; assert `proc_section` not in layout
3. `test_non_sandbox_mode_unchanged` — patch sandbox=False; assert `proc_section` visible, no `apps_section`
4. `test_running_app_info_dataclass` — construct `RunningAppInfo`, verify fields
5. `test_running_apps_worker_falls_back_without_pyobjc` — patch NSWorkspace import failure; worker emits empty list
6. `test_running_apps_card_populate_table` — patch `is_sandboxed=True`, create panel, call `slot_apps_updated([...])`, verify table rows
7. `test_running_apps_search_filter` — populate table with 3 apps, type search, verify hidden rows
8. `test_running_apps_retranslate_ui` — sandbox=True, call `retranslate_ui()`, verify GroupBox title and column headers
9. `test_running_apps_worker_stopped_on_close` — sandbox=True panel, open, close; verify worker thread not alive

**Run command:** `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_system_status_panel.py -v -x 2>&1 | tail -30`  
**Expected:** All new tests FAIL (AttributeError / ImportError — not yet implemented)

---

## Task 2: Add `RunningAppInfo` dataclass and `RunningAppsWorker` to `system_status_panel.py`

**File:** `src/atbcmder/ui/system_tools/system_status_panel.py`

Add after imports section:

```python
from dataclasses import dataclass, field

@dataclass
class RunningAppInfo:
    name: str
    pid: int
    bundle_id: str = ""
    status: str = "Background"   # "Active" | "Background" | "Accessory"
    icon_pixmap: Optional[Any] = None  # QPixmap or None
    launch_date: str = ""
```

Add `RunningAppsWorker(QThread)` class:
- Uses `NSWorkspace.sharedWorkspace().runningApplications()` via PyObjC
- Maps `NSApplicationActivationPolicy` to status strings
- Extracts app icon via `NSImage → CGImage → bytes → QPixmap`
- Falls back to `[]` if PyObjC unavailable or on non-Darwin
- Polls every 3 seconds via internal loop with `msleep(3000)` and `_stop_flag`
- Emits `apps_updated = Signal(list)` signal

**Run command:** `PYTHONPATH=src conda run -n ATBCmder python -c "from atbcmder.ui.system_tools.system_status_panel import RunningAppInfo, RunningAppsWorker; print('OK')"`  
**Expected:** Prints `OK`

---

## Task 3: Add `_create_running_apps_card()` method

**File:** `src/atbcmder/ui/system_tools/system_status_panel.py`

In `SystemStatusPanel` class, add `_create_running_apps_card() -> QGroupBox`:
- GroupBox: `tr("Running Applications")` with objectName `"appsSection"`
- Search bar: `QLineEdit`, placeholder `tr("Search by name, PID, or bundle ID…")`, connected to `_on_apps_search_changed()`
- Table: `QTableWidget` with columns: Icon, Name, PID, Status, Launch Time, Bundle ID
  - Column 0 (Icon): fixed 32px width, non-sortable
  - Column 1 (Name): stretch
  - Column 2 (PID): ResizeToContents, numeric sort
  - Column 3 (Status): ResizeToContents
  - Column 4 (Launch Time): ResizeToContents
  - Column 5 (Bundle ID): ResizeToContents
  - Right-click context menu via `customContextMenuRequested`
- Store refs: `self.apps_table`, `self.apps_search_input`

**Run command:** `PYTHONPATH=src conda run -n ATBCmder python -c "
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
import sys
app = QApplication.instance() or QApplication(sys.argv)
with patch('atbcmder.platform.macos_sandbox.is_sandboxed', return_value=True):
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    p = SystemStatusPanel()
    assert hasattr(p, 'apps_table'), 'apps_table missing'
    assert hasattr(p, 'apps_section'), 'apps_section missing'
    print('OK')
"`  
**Expected:** Prints `OK`

---

## Task 4: Modify `_build_ui()` for sandbox dual-mode branch

**File:** `src/atbcmder/ui/system_tools/system_status_panel.py`

In `_build_ui()`, replace:
```python
self.proc_section = self._create_processes_card()
main_layout.addWidget(self.proc_section, 1)

if is_sandboxed():
    self.proc_section.setVisible(False)
    self.proc_section.hide()
```

With:
```python
if is_sandboxed():
    self.apps_section = self._create_running_apps_card()
    main_layout.addWidget(self.apps_section, 1)
else:
    self.proc_section = self._create_processes_card()
    main_layout.addWidget(self.proc_section, 1)
```

Also in `__init__`, add sandbox worker initialization:
```python
if is_sandboxed():
    self._apps_worker = RunningAppsWorker()
    self._apps_worker.apps_updated.connect(self.slot_apps_updated)
    self._apps_worker.start()
else:
    self._apps_worker = None
```

**Run command:** `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_system_status_panel.py::test_sandbox_mode_shows_running_apps_card -v`  
**Expected:** PASS

---

## Task 5: Add `slot_apps_updated()` and `_populate_running_apps_table()`

**File:** `src/atbcmder/ui/system_tools/system_status_panel.py`

Add `slot_apps_updated(apps: list) -> None`:
- Calls `_populate_running_apps_table(apps)`

Add `_populate_running_apps_table(apps: list[RunningAppInfo]) -> None`:
- Preserves sort order and scroll position
- `setUpdatesEnabled(False)` during batch update
- Creates/updates rows: icon label (QLabel with pixmap), name, PID (NumericTableWidgetItem), status, launch time, bundle ID
- Applies current search filter after populating
- Re-enables updates and calls `viewport().update()`

Add `_on_apps_search_changed(text: str) -> None`:
- Filters `apps_table` rows by substring match on name, PID, or bundle ID (case-insensitive)

**Run command:** `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_system_status_panel.py::test_running_apps_card_populate_table tests/test_system_status_panel.py::test_running_apps_search_filter -v`  
**Expected:** Both PASS

---

## Task 6: Add sandbox context menu handler

**File:** `src/atbcmder/ui/system_tools/system_status_panel.py`

Add `_show_apps_context_menu(pos: QPoint) -> None`:
- Retrieves selected row → `RunningAppInfo` data (stored via `Qt.ItemDataRole.UserRole` on name item)
- Creates `QMenu` with actions:
  - `tr("Quit %1")` → `_quit_app(app_info, force=False)`
  - `tr("Force Quit %1")` → `_quit_app(app_info, force=True)`
  - separator
  - `tr("Bring to Front")` → `_bring_app_to_front(app_info)`
  - `tr("Reveal in Finder")` → `_reveal_app_in_finder(app_info)`

Add `_quit_app(app_info: RunningAppInfo, force: bool) -> None`:
- Confirm dialog: `QMessageBox.question()`
- PyObjC: `NSWorkspace.sharedWorkspace().runningApplications()` → find by PID → `app.terminate()` or `app.forceTerminate()`
- Catch all exceptions, log warning on failure

Add `_bring_app_to_front(app_info: RunningAppInfo) -> None`:
- PyObjC: find by PID → `app.activateWithOptions_(0)`
- Catch exceptions

Add `_reveal_app_in_finder(app_info: RunningAppInfo) -> None`:
- `subprocess.Popen(["open", "-R", bundle_path])` where bundle_path from `app.bundleURL().path()`

**Run command:** `PYTHONPATH=src conda run -n ATBCmder python -c "
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
import sys
app = QApplication.instance() or QApplication(sys.argv)
with patch('atbcmder.platform.macos_sandbox.is_sandboxed', return_value=True):
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    p = SystemStatusPanel()
    assert hasattr(p, '_show_apps_context_menu')
    assert hasattr(p, '_quit_app')
    print('OK')
"`  
**Expected:** Prints `OK`

---

## Task 7: Update `retranslate_ui()` for sandbox card

**File:** `src/atbcmder/ui/system_tools/system_status_panel.py`

In `retranslate_ui()`, add sandbox branch:
```python
if hasattr(self, 'apps_section'):
    self.apps_section.setTitle(tr("Running Applications"))
    self.apps_search_input.setPlaceholderText(tr("Search by name, PID, or bundle ID…"))
    self.apps_table.setHorizontalHeaderLabels([
        "",  # Icon column (no label)
        tr("Name"),
        tr("PID"),
        tr("Status"),
        tr("Launch Time"),
        tr("Bundle ID"),
    ])
```

Also guard non-sandbox strings:
```python
if hasattr(self, 'proc_section'):
    self.proc_section.setTitle(tr("Top Processes"))
    ...
```

**Run command:** `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_system_status_panel.py::test_running_apps_retranslate_ui -v`  
**Expected:** PASS

---

## Task 8: Update `_cleanup_on_close()` for worker thread

**File:** `src/atbcmder/ui/system_tools/system_status_panel.py`

In `_cleanup_on_close()`, add:
```python
if self._apps_worker is not None and self._apps_worker.isRunning():
    self._apps_worker.stop()
    self._apps_worker.quit()
    self._apps_worker.wait(2000)
```

**Run command:** `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_system_status_panel.py::test_running_apps_worker_stopped_on_close -v`  
**Expected:** PASS

---

## Task 9: i18n — Add new msgids to `.pot` file and all 31 `.po` files

**Files:** `src/atbcmder/locale/atbcmder.pot`, all `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po`

New strings to add (with translations for all 31 languages):
- `"Running Applications"` — Chinese: "运行中的应用程序"
- `"Search by name, PID, or bundle ID…"` — Chinese: "按名称、PID 或 Bundle ID 搜索…"
- `"Name"` — Chinese: "名称"
- `"Status"` — Chinese: "状态"
- `"Launch Time"` — Chinese: "启动时间"
- `"Bundle ID"` — Chinese: "Bundle ID"
- `"Active"` — Chinese: "前台活跃"
- `"Background"` — Chinese: "后台运行"
- `"Accessory"` — Chinese: "菜单栏常驻"
- `"Quit %1"` — Chinese: "退出 %1"
- `"Force Quit %1"` — Chinese: "强制退出 %1"
- `"Bring to Front"` — Chinese: "切换到前台"
- `"Reveal in Finder"` — Chinese: "在访达中显示"
- `"Quit application '%1'?"` — Chinese: "确定要退出应用程序"%1"吗？"
- `"Force quit '%1'?"` — Chinese: "确定要强制退出"%1"吗？"
- `"Failed to quit '%1': %2"` — Chinese: "退出"%1"失败：%2"

Use `scripts/compile_translations.sh` or equivalent to compile `.mo` files.

**Run command:** `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_audit_i18n.py -v -x 2>&1 | tail -20`  
**Expected:** PASS

---

## Task 10: Run Full Test Suite

**Run command:** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_system_status_panel.py -v 2>&1 | tail -40`

Then: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -x --timeout=60 -q 2>&1 | tail -30`

**Expected:** All tests pass, zero regressions (existing 2 baseline failures remain, no new failures)

---

## Task 11: Commit and Transition to Review

```bash
git add -A
git commit -m "feat(system-status): sandbox dual-mode running apps view (fixes #102)"
python3 scripts/github_agent_helper.py set-state --state reviewing
```
