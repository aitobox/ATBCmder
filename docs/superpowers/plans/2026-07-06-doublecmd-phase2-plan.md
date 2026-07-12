# Double Commander Refactor Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the remaining functional gaps identified in the design spec: File Panel filtering (QuickSearch/QuickFilter), Drive/Volume bar, File Attributes Editor, and Enhanced Viewer/Editor dialogs.

**Architecture:** Build upon the existing PySide6 MVC framework. Enhance `FileSystemModel` with filtering capabilities, add UI components for the volume bar and quick search/filter inputs to `FilePanel`, wire up the `PropertiesDialog`, and flesh out the `ViewerDialog` and `EditorDialog` with multi-mode viewing and editing features.

**Tech Stack:** Python 3, PySide6, pytest, pytest-qt.

## Global Constraints

- Target macOS native patterns, using PySide6's automatically mapped Command key modifier for control sequences where appropriate.
- Save configuration compatibility in XML format at `~/Library/Application Support/doublecmd/doublecmd.xml`.
- DRY, YAGNI, TDD, frequent commits.

---

### Task 1: File Panel QuickSearch & QuickFilter

**Files:**
- Modify: `src/atbcmder/core/fs_model.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_file_panel_filtering.py`

**Interfaces:**
- Consumes: None
- Produces: 
  - `FileSystemModel.set_filter(query: str)` method for substring/regex filtering of the entries list.
  - `FilePanel` UI elements: A hidden-by-default `QLineEdit` at the bottom for quick search/filter input.
  - `cmd_QuickSearch` and `cmd_QuickFilter` handlers in `MainWindow` that focus the input.

- [ ] **Step 1: Write model filtering tests**
  Create `tests/test_file_panel_filtering.py`:
  ```python
  from atbcmder.core.fs_model import FileSystemModel, FileEntry
  from PySide6.QtCore import Qt

  def test_fs_model_filtering(tmp_path):
      d = tmp_path / "testdir"
      d.mkdir()
      (d / "apple.txt").write_text("")
      (d / "banana.txt").write_text("")
      (d / "cherry.jpg").write_text("")
      
      model = FileSystemModel()
      model.navigate_to(str(d))
      # Wait for load... (in a real test, mock or wait for signal)
      # Assuming loader finishes synchronously for this simple test mock
      model._loader.run() # Force sync load for testing
      model._entries = model._loader.entries # Direct inject for testing
      
      model.set_filter("txt")
      entries = model.entries()
      names = [e.name for e in entries]
      assert "apple.txt" in names
      assert "banana.txt" in names
      assert "cherry.jpg" not in names
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_file_panel_filtering.py`
  Expected: FAIL (`FileSystemModel` has no attribute `set_filter`).

- [ ] **Step 3: Implement QuickSearch/QuickFilter in model and UI**
  Add `set_filter(self, filter_text: str)` to `FileSystemModel`. When set, it should filter `_entries` based on name substring.
  In `FilePanel`, add a `QLineEdit` (hidden by default) and a method to show/focus it. When its text changes, call `model.set_filter()`.
  In `MainWindow`, implement `cmd_QuickSearch` and `cmd_QuickFilter` to trigger the search box on the active panel.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_file_panel_filtering.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/core/fs_model.py src/atbcmder/ui/file_panel.py src/atbcmder/ui/main_window.py tests/test_file_panel_filtering.py && git commit -m "feat: implement QuickSearch and QuickFilter for file panels"`

---

### Task 2: Drive/Volume Bar Implementation

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `os.statvfs` or `psutil` (if available, else fallback) to get disk space.
- Produces:
  - `DriveBar` widget within `FilePanel` displaying volume buttons/dropdown.

- [ ] **Step 1: Implement Drive Bar UI**
  In `src/atbcmder/ui/file_panel.py`, add a `QHBoxLayout` above the tab widget. Populate it with standard Unix mount points (e.g., `/`, `/System/Volumes/Data`, `/Volumes/*` on macOS).
  Add a label to show free/total space for the currently active drive. Update this label when navigating to a new path.

- [ ] **Step 2: Connect Drive Bar to navigation**
  When a volume button/dropdown is selected, navigate the `FilePanel`'s model to that root path.

- [ ] **Step 3: Commit changes**
  Run: `git add src/atbcmder/ui/file_panel.py && git commit -m "feat: add Drive/Volume bar to file panels"`

---

### Task 3: Attributes Editor Completion

**Files:**
- Modify: `src/atbcmder/ui/properties_dlg.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_properties.py`

**Interfaces:**
- Consumes: `os.chmod`, `os.chown`
- Produces:
  - Functional `PropertiesDialog` that saves changes to the file system.

- [ ] **Step 1: Write attributes editor test**
  Create `tests/test_properties.py`:
  ```python
  import os
  import stat
  from atbcmder.ui.properties_dlg import PropertiesDialog
  from PySide6.QtWidgets import QApplication

  def test_properties_chmod(tmp_path):
      app = QApplication.instance() or QApplication([])
      f = tmp_path / "test_perm.txt"
      f.write_text("")
      os.chmod(f, 0o644)
      
      dlg = PropertiesDialog(str(f))
      # Simulate checking the execute bit for owner
      dlg.chk_owner_exec.setChecked(True)
      dlg.accept() # Or however saving is triggered
      
      mode = os.stat(f).st_mode
      assert bool(mode & stat.S_IXUSR) is True
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_properties.py`
  Expected: FAIL.

- [ ] **Step 3: Implement Properties saving logic**
  In `src/atbcmder/ui/properties_dlg.py`, add logic to the OK button to read checkbox states and apply `os.chmod`. Ensure `MainWindow` correctly triggers this dialog via `cmd_SetFileProperties` and `cmd_Properties`.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_properties.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/ui/properties_dlg.py src/atbcmder/ui/main_window.py tests/test_properties.py && git commit -m "feat: complete file attributes and permissions editor"`

---

### Task 4: Viewer (F3) & Editor (F4) Enhancements

**Files:**
- Modify: `src/atbcmder/ui/viewer.py`
- Modify: `src/atbcmder/ui/editor.py`

**Interfaces:**
- Consumes: None
- Produces:
  - `ViewerDialog` with Hex view toggle.
  - `EditorDialog` with basic line numbers and robust save handling.

- [ ] **Step 1: Enhance ViewerDialog**
  Modify `src/atbcmder/ui/viewer.py` to add a button/toggle for "Hex View". When enabled, read the file in binary and format output as hex dump.

- [ ] **Step 2: Enhance EditorDialog**
  Modify `src/atbcmder/ui/editor.py` to ensure file saving handles permissions errors gracefully (show `QMessageBox.critical`). Add a dirty flag to warn on close if unsaved changes exist.

- [ ] **Step 3: Commit changes**
  Run: `git add src/atbcmder/ui/viewer.py src/atbcmder/ui/editor.py && git commit -m "feat: enhance Viewer with Hex mode and Editor with save protections"`
