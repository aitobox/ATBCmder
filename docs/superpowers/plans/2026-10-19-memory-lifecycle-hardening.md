# Memory Lifecycle Hardening (Phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 1.1GB+ memory leak in ATBCmder by guaranteeing that all `UniversalViewerDialog`, `EditorWindow`, and modal dialog instances are destroyed and their underlying macOS `IOSurface` backing stores released upon window close.

**Architecture:** Enforce `Qt.WidgetAttribute.WA_DeleteOnClose` and deterministic `deleteLater()` on all top-level viewer/editor windows and modal dialogs, breaking retain cycles with `MainWindow` and decoupling closures that hold strong object references.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, shiboken6, macOS Darwin VM/Allocators.

**Spec:** `docs/superpowers/specs/2026-10-19-memory-lifecycle-hardening-spec.md`

## Global Constraints
- All UI control text must preserve full i18n support (`tr()` / `safe_tr()`).
- All functions must have complete type annotations.
- No bare `except:` clauses; handle specific exceptions cleanly.
- Must run cleanly in conda environment `ATBCmder` on macOS.

## Review Focus
1. `UniversalViewerDialog` closing must not trigger `RuntimeError: Internal C++ object already deleted` in active timers or signal handlers.
2. Closing a viewer or editor must prune it from `MainWindow._open_viewers` / `MainWindow._open_editors` without delay.
3. Modal dialogs closed via Cancel, Close button (X), or Escape must still be destroyed cleanly.
4. Calling `compact_memory()` after window deletion must successfully invoke macOS pressure relief without crashing.
5. All 33 existing test suites must pass without regressions.

---

### Task 1: Harden UniversalViewerDialog Lifecycle and Teardown

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/dialog.py:160-175`, `535-565`
- Modify: `src/atbcmder/ui/main_window.py:3013-3048`
- Test: `tests/test_memory_lifecycle.py`

**Interfaces:**
- Consumes: `UniversalViewerDialog.__init__`, `UniversalViewerDialog.closeEvent`, `MainWindow._show_viewer`
- Produces: Guaranteed destruction of `UniversalViewerDialog` on close, emitting `destroyed` and reclaiming `IOSurface`

- [ ] **Step 1: Write the failing test for UniversalViewerDialog destruction**

```python
# In tests/test_memory_lifecycle.py
def test_universal_viewer_deleted_on_close(qtbot, tmp_path):
    import shiboken6
    from PySide6.QtCore import Qt, QCoreApplication
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

    test_file = tmp_path / "sample.txt"
    test_file.write_text("Hello memory test")

    viewer = UniversalViewerDialog(str(test_file))
    qtbot.addWidget(viewer)
    viewer.show()
    assert shiboken6.isValid(viewer)

    viewer.close()
    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(viewer)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_memory_lifecycle.py::test_universal_viewer_deleted_on_close -v`
Expected: FAIL (because viewer is merely hidden and still valid in C++).

- [ ] **Step 3: Implement `WA_DeleteOnClose` in `UniversalViewerDialog` and `MainWindow._show_viewer`**

1. In `src/atbcmder/ui/universal_viewer/dialog.py`:
   - Set `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)` in `__init__`.
   - In `closeEvent()`, call `self.deleteLater()` if close is accepted.
2. In `src/atbcmder/ui/main_window.py` in `_show_viewer(self, viewer)`:
   - Ensure `viewer.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`.
   - Update `_on_viewer_closed` to avoid capturing `v=viewer` as a default argument closure; use weak reference or connect directly, prune list, and call `compact_memory()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_memory_lifecycle.py::test_universal_viewer_deleted_on_close -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_memory_lifecycle.py src/atbcmder/ui/universal_viewer/dialog.py src/atbcmder/ui/main_window.py
git commit -m "fix(viewer): enable WA_DeleteOnClose and safe teardown on UniversalViewerDialog"
```

---

### Task 2: Harden EditorWindow Lifecycle and Teardown

**Files:**
- Modify: `src/atbcmder/ui/editor/window.py:90-105`, `1024-1065`
- Modify: `src/atbcmder/ui/main_window.py:3049-3078`
- Test: `tests/test_memory_lifecycle.py`

**Interfaces:**
- Consumes: `EditorWindow.__init__`, `EditorWindow.closeEvent`, `MainWindow._show_editor`
- Produces: Guaranteed destruction of `EditorWindow` on close

- [ ] **Step 1: Write the failing test for EditorWindow destruction**

```python
# In tests/test_memory_lifecycle.py
def test_editor_window_deleted_on_close(qtbot, tmp_path):
    import shiboken6
    from PySide6.QtCore import QCoreApplication
    from atbcmder.ui.editor.window import EditorWindow

    test_file = tmp_path / "sample_edit.txt"
    test_file.write_text("Editor content")

    editor = EditorWindow(str(test_file))
    qtbot.addWidget(editor)
    editor.show()
    assert shiboken6.isValid(editor)

    editor.close()
    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(editor)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_memory_lifecycle.py::test_editor_window_deleted_on_close -v`
Expected: FAIL (because editor is merely hidden and still valid in C++).

- [ ] **Step 3: Implement `WA_DeleteOnClose` in `EditorWindow` and `MainWindow._show_editor`**

1. In `src/atbcmder/ui/editor/window.py`:
   - Set `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)` in `__init__`.
   - In `closeEvent()`: call `self.deleteLater()` when closing.
2. In `src/atbcmder/ui/main_window.py` in `_show_editor(self, editor)`:
   - Ensure `editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`.
   - In `_on_editor_closed`, prune safely from `self._open_editors` and trigger `compact_memory()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_memory_lifecycle.py::test_editor_window_deleted_on_close -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/editor/window.py src/atbcmder/ui/main_window.py tests/test_memory_lifecycle.py
git commit -m "fix(editor): enable WA_DeleteOnClose and safe teardown on EditorWindow"
```

---

### Task 3: Harden Modal Dialogs Lifecycle Across MainWindow and System Tools

**Files:**
- Modify: `src/atbcmder/ui/main_window.py` (modal invocations: `SyncDirsDialog`, `CopyDialog`, `DiffViewerDialog`, etc.)
- Modify: `src/atbcmder/ui/dialogs.py:25-35`, `125-135`, `290-300`, `365-375`, `490-500`
- Modify: `src/atbcmder/ui/sync_dirs_dlg.py:1042-1065`
- Modify: `src/atbcmder/ui/copy_dialog.py:42-55`
- Modify: `src/atbcmder/ui/diff_viewer.py:352-370`
- Modify: `src/atbcmder/ui/multi_rename.py:24-35`
- Modify: `src/atbcmder/ui/properties_dlg.py:22-35`
- Modify: `src/atbcmder/ui/system_tools/disk_analyze_panel.py:264-280`
- Modify: `src/atbcmder/ui/system_tools/system_status_panel.py:168-185`
- Modify: `src/atbcmder/ui/system_tools/clean_panel.py:145-160`
- Modify: `src/atbcmder/ui/system_tools/uninstall_panel.py:86-100`
- Test: `tests/test_memory_lifecycle.py`

**Interfaces:**
- Consumes: Dialog `__init__` and `main_window.py` modal invocation patterns
- Produces: Complete elimination of orphaned modal dialogs in `MainWindow.children()`

- [ ] **Step 1: Write test verifying modal dialogs are destroyed after exec()**

```python
# In tests/test_memory_lifecycle.py
def test_modal_dialog_destroyed_after_exec(qtbot, qapp):
    import shiboken6
    from PySide6.QtWidgets import QDialog, QWidget
    from PySide6.QtCore import QTimer, QCoreApplication
    from atbcmder.ui.copy_dialog import CopyDialog

    parent = QWidget()
    initial_children = len(parent.children())

    dlg = CopyDialog(["/fake/path"], "/dest", parent=parent)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    QTimer.singleShot(50, dlg.reject)
    dlg.exec()
    dlg.deleteLater()

    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(dlg)
    assert len(parent.children()) == initial_children
```

- [ ] **Step 2: Run test to verify behavior**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_memory_lifecycle.py::test_modal_dialog_destroyed_after_exec -v`
Expected: PASS (as baseline for deletion pattern).

- [ ] **Step 3: Apply `WA_DeleteOnClose` and `deleteLater()` across dialogs**

1. Set `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)` in:
   - `CopyDialog` (`src/atbcmder/ui/copy_dialog.py`)
   - `SyncDirsDialog` (`src/atbcmder/ui/sync_dirs_dlg.py`)
   - `DiffViewerDialog` (`src/atbcmder/ui/diff_viewer.py`)
   - `MultiRenameDialog` (`src/atbcmder/ui/multi_rename.py`)
   - `PropertiesDialog` (`src/atbcmder/ui/properties_dlg.py`)
   - `AboutDialog`, `DirConflictDialog`, `OverwriteDialog`, `ReleaseNotesDialog` (`src/atbcmder/ui/dialogs.py`)
   - `DiskAnalyzePanel`, `SystemStatusPanel`, `CleanPanel`, `UninstallPanel` (`src/atbcmder/ui/system_tools/`)
2. In `src/atbcmder/ui/main_window.py`, wherever modal dialogs are executed:
   - Ensure `dlg.deleteLater()` is invoked in a `finally` block or immediately after `dlg.exec()`.

- [ ] **Step 4: Run test to verify all dialog tests pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_memory_lifecycle.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/ tests/test_memory_lifecycle.py
git commit -m "fix(dialogs): enforce WA_DeleteOnClose and deterministic deletion on all modal dialogs"
```

---

### Task 4: Full Regression Testing & Memory Pressure Verification

**Files:**
- Modify: `tests/test_memory_lifecycle.py`
- Verify: Full pytest test suite

**Interfaces:**
- Consumes: All UI components modified in Tasks 1-3
- Produces: Comprehensive automated regression verification

- [ ] **Step 1: Write integration test simulating repeated file preview & dialog launches**

```python
# In tests/test_memory_lifecycle.py
def test_repeated_viewer_and_dialog_churn_no_leak(qtbot, tmp_path):
    import shiboken6
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QCoreApplication
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    from atbcmder.platform.macos_memory import compact_memory

    parent = QWidget()
    initial_child_count = len(parent.children())

    f = tmp_path / "test.txt"
    f.write_text("Test content\n" * 100)

    for _ in range(10):
        v = UniversalViewerDialog(str(f), parent=parent)
        v.show()
        v.close()
        QCoreApplication.sendPostedEvents()
        QCoreApplication.processEvents()

    compact_memory()
    QCoreApplication.processEvents()
    assert len(parent.children()) == initial_child_count
```

- [ ] **Step 2: Run the memory lifecycle test suite**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_memory_lifecycle.py -v`
Expected: PASS

- [ ] **Step 3: Run the full test suite to guarantee zero regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: PASS (all tests pass except known pre-existing test_tab_panel_focus_navigation)

- [ ] **Step 4: Commit**

```bash
git add tests/test_memory_lifecycle.py
git commit -m "test(memory): add repeated viewer and dialog churn lifecycle regression tests"
```
