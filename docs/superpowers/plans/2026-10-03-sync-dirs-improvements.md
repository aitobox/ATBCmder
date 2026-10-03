# Directory Synchronizer (cm_SyncDirs) Comprehensive Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix critical filtering bugs, prevent UI state deadlocks, add `OP_DELETE_BOTH`, implement `Config` persistence, add filter history ComboBox, integrate Duplicates/Singles filtering dimensions, and enhance error reporting in ATBCmder's directory synchronization feature.

**Architecture:** Extend the existing `SyncDiffItem` models and `SyncExecuteWorker` to support `OP_DELETE_BOTH`. Refactor `SyncDirsDialog`'s display filtering into 5 directional/action checkboxes plus 2 dimension checkboxes (Duplicates/Singles). Upgrade `filter_edit` to an editable `QComboBox` backed by `Config().get/set("sync_dirs", ...)`. Add `SyncErrorsDialog` for robust, scrollable error reporting.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, pytest-qt.

**Spec:** `docs/superpowers/specs/2026-10-03-sync-dirs-improvements-design.md`

## Global Constraints

- Code changes must adhere to Python 3.12+ type annotations (`-> None`, etc.).
- All user-visible strings must be wrapped in `tr(...)` or `ntr(...)`.
- Zero regressions in existing 33 tests in `tests/test_sync_dirs.py`.
- No synchronous file I/O on UI thread during state changes (e.g., in `_on_asymmetric_changed`).

---

### Task 1: Add `OP_DELETE_BOTH` & Executor / PerformDialog Extensions

**Files:**
- Modify: `src/atbcmder/ui/sync_dirs_dlg.py:30-60, 500-600, 710-760, 840-930`
- Test: `tests/test_sync_dirs.py`

**Interfaces:**
- Consumes: `SyncDiffItem`, `SyncExecuteWorker`, `SyncPerformDialog`
- Produces: `OP_DELETE_BOTH = "X-X"`, handling in `SyncExecuteWorker.run()`, options in `SyncPerformDialog`

- [ ] **Step 1: Write the failing tests for `OP_DELETE_BOTH` execution**

```python
def test_sync_execute_delete_both(twin_dirs):
    """OP_DELETE_BOTH must delete the item on both left and right sides."""
    left, right = twin_dirs
    (left / "obsolete.txt").write_text("left copy")
    (right / "obsolete.txt").write_text("right copy")

    diff = SyncDiffItem(
        rel_path="obsolete.txt",
        operation=OP_DELETE_BOTH,
        description="Delete on Both",
        left_path=str(left / "obsolete.txt"),
        right_path=str(right / "obsolete.txt"),
        left_size=9,
        right_size=10,
    )

    success, msg, errors = _run_execute([diff], left_dir=str(left), right_dir=str(right))
    assert success is True
    assert errors == 0
    assert not (left / "obsolete.txt").exists()
    assert not (right / "obsolete.txt").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py::test_sync_execute_delete_both -v`
Expected: FAIL with `NameError: name 'OP_DELETE_BOTH' is not defined`

- [ ] **Step 3: Implement minimal code for `OP_DELETE_BOTH`**

1. Define `OP_DELETE_BOTH = "X-X"` in `src/atbcmder/ui/sync_dirs_dlg.py`.
2. Update `SyncExecuteWorker.run()`:
   ```python
   elif diff.operation == OP_DELETE_BOTH:
       if os.path.lexists(diff.left_path):
           candidate_left_dirs.add(os.path.dirname(diff.left_path))
           self._delete_item(diff.left_path, diff.is_directory)
       if os.path.lexists(diff.right_path):
           candidate_right_dirs.add(os.path.dirname(diff.right_path))
           self._delete_item(diff.right_path, diff.is_directory)
       log_operation(f"Delete both {diff.left_path} & {diff.right_path}", [LogCategory.DELETE], LogStatus.SUCCESS)
       success_count += 1
   ```
3. Update `SyncPerformDialog`:
   - Add `self.del_b = sum(1 for d in diffs if d.operation == OP_DELETE_BOTH)`
   - Add `self.chk_delete_both = QCheckBox(tr("Delete on Both (%d %s)") % (self.del_b, ntr("item", "items", self.del_b)), self)`
   - Add `if self.chk_delete_both.isChecked(): ops.add(OP_DELETE_BOTH)` to `enabled_operations()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -k test_sync_execute_delete_both -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/sync_dirs_dlg.py tests/test_sync_dirs.py
git commit -m "feat(sync): add OP_DELETE_BOTH operation support in executor and perform dialog"
```

---

### Task 2: Fix P0 Filter Decoupling, Add Duplicates/Singles Filters & Context Menu Actions

**Files:**
- Modify: `src/atbcmder/ui/sync_dirs_dlg.py:930-1060, 1220-1310, 1370-1410, 1540-1610`
- Test: `tests/test_sync_dirs.py`

**Interfaces:**
- Consumes: `SyncDirsDialog`, `_apply_display_filter`, `_OP_CYCLE`
- Produces: Decoupled filter checkboxes (`show_copy_right_cb`, `show_copy_left_cb`, `show_delete_cb`, `show_equal_cb`, `show_conflict_cb`, `show_duplicates_cb`, `show_singles_cb`), `OP_DELETE_BOTH` in context menu & cycling

- [ ] **Step 1: Write failing tests for decoupled display filtering and Duplicates/Singles**

```python
def test_filter_decoupling_and_duplicates_singles(qtbot, twin_dirs):
    """Check that delete filter is separated from copy left and duplicates/singles can filter."""
    left, right = twin_dirs
    (left / "f_equal.txt").write_text("same")
    (right / "f_equal.txt").write_text("same")
    (left / "f_left.txt").write_text("left")
    (right / "f_right.txt").write_text("right")

    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    dlg._on_compare()
    qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 3, timeout=20000)

    # By default, duplicates and singles are checked
    assert dlg.show_duplicates_cb.isChecked() is True
    assert dlg.show_singles_cb.isChecked() is True

    # Uncheck singles -> only duplicates should remain visible (if matching op filter)
    dlg.show_equal_cb.setChecked(True)
    dlg.show_singles_cb.setChecked(False)
    # Only f_equal.txt is a duplicate
    visible_rel_paths = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
    assert "f_equal.txt" in visible_rel_paths
    assert "f_left.txt" not in visible_rel_paths
    assert "f_right.txt" not in visible_rel_paths
    dlg.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -k test_filter_decoupling_and_duplicates_singles -v`
Expected: FAIL with `AttributeError: 'SyncDirsDialog' object has no attribute 'show_duplicates_cb'`

- [ ] **Step 3: Implement decoupled filtering and Duplicates/Singles**

1. In `SyncDirsDialog.__init__`:
   - Replace old filter buttons with:
     - `self.show_copy_right_cb = QCheckBox(tr("→ Copy Right"), self)`
     - `self.show_copy_left_cb = QCheckBox(tr("← Copy Left"), self)`
     - `self.show_delete_cb = QCheckBox(tr("✕ Delete"), self)`
     - `self.show_equal_cb = QCheckBox(tr("= Equal"), self)`
     - `self.show_conflict_cb = QCheckBox(tr("≠ Conflict / Skip"), self)`
     - `self.show_duplicates_cb = QCheckBox(tr("Duplicates"), self)`
     - `self.show_singles_cb = QCheckBox(tr("Singles"), self)`
   - Set initial checks: `copy_right=True`, `copy_left=True`, `delete=True`, `equal=False`, `conflict=True`, `duplicates=True`, `singles=True`.
2. Update `_apply_display_filter`:
   - Direction/Operation check:
     - if `OP_COPY_RIGHT` in checked: add
     - if `OP_COPY_LEFT` in checked: add
     - if `OP_DELETE_RIGHT`, `OP_DELETE_LEFT`, `OP_DELETE_BOTH`: check `self.show_delete_cb.isChecked()`
     - if `OP_EQUAL`: check `self.show_equal_cb.isChecked()`
     - if `OP_CONFLICT`, `OP_DO_NOTHING`: check `self.show_conflict_cb.isChecked()`
   - Dimension check:
     - `is_dup = (d.left_size >= 0 or d.left_is_dir) and (d.right_size >= 0 or d.right_is_dir)`
     - If `is_dup` and not `show_duplicates_cb.isChecked()`: skip
     - If not `is_dup` and not `show_singles_cb.isChecked()`: skip
3. Update `_OP_CYCLE`:
   - `[OP_COPY_RIGHT, OP_COPY_LEFT, OP_DO_NOTHING, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH]`
4. Update `_detail_for_item`:
   - `elif item.operation == OP_DELETE_BOTH: return tr("Delete on Both")`
5. Update `_show_context_menu`:
   - Add `act_db = menu.addAction(tr("Delete on Both (X-X)"))`
   - Connect `act_db.triggered.connect(lambda: apply_op(OP_DELETE_BOTH))`

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -v`
Expected: PASS all tests

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/sync_dirs_dlg.py tests/test_sync_dirs.py
git commit -m "fix(sync): decouple delete filter from copy left and add duplicates/singles filters"
```

---

### Task 3: Config Persistence, Filter History ComboBox & Interlocking Options

**Files:**
- Modify: `src/atbcmder/ui/sync_dirs_dlg.py:930-1030, 1140-1180, 1720-1760`
- Test: `tests/test_sync_dirs.py`

**Interfaces:**
- Consumes: `Config()`, `QComboBox`
- Produces: Persistent sync settings, filter mask dropdown history, `by_content`/`ignore_date` interlocking

- [ ] **Step 1: Write failing tests for Config persistence and interlocking**

```python
def test_sync_dialog_config_persistence_and_interlock(qtbot, twin_dirs):
    """Test that sync dialog loads/saves settings to Config and interlocks options."""
    from atbcmder.core.config import Config
    left, right = twin_dirs

    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)

    # Change settings
    dlg.asymmetric_cb.setChecked(True)
    dlg.filter_edit.setCurrentText("*.log;*.tmp")
    dlg._save_settings()
    dlg.close()

    # Re-open dialog and check if restored
    dlg2 = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg2)
    assert dlg2.asymmetric_cb.isChecked() is True
    assert dlg2.filter_edit.currentText() == "*.log;*.tmp"

    # Test interlocking: checking by_content disables ignore_date
    dlg2.content_cb.setChecked(True)
    assert dlg2.ignore_date_cb.isEnabled() is False
    dlg2.content_cb.setChecked(False)
    assert dlg2.ignore_date_cb.isEnabled() is True
    dlg2.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -k test_sync_dialog_config_persistence_and_interlock -v`
Expected: FAIL with `AttributeError: 'QLineEdit' object has no attribute 'setCurrentText'`

- [ ] **Step 3: Implement Config persistence and QComboBox history**

1. Replace `self.filter_edit = QLineEdit(self.settings_group)` with editable `QComboBox`:
   ```python
   self.filter_edit = QComboBox(self.settings_group)
   self.filter_edit.setEditable(True)
   self.filter_edit.setInsertPolicy(QComboBox.InsertPolicy.InsertAtTop)
   self.filter_edit.setFixedWidth(140)
   ```
2. Implement `_load_settings(self)`:
   - Read from `Config()` section `sync_dirs`:
     - `recursive` (default True)
     - `by_content` (default False)
     - `ignore_date` (default False)
     - `asymmetric` (default False)
     - `filter_history` (list, default `["*.*"]`)
     - `last_filter` (str, default `"*.*"`)
     - Display filter states (`show_copy_right`, `show_copy_left`, `show_delete`, `show_equal`, `show_conflict`, `show_duplicates`, `show_singles`)
3. Implement `_save_settings(self)`:
   - Save current checkbox states and current filter history to `Config().set("sync_dirs", ...)`.
   - On `_on_compare()`, insert current text to `filter_edit` if non-empty, deduplicate, limit to 15 items.
4. Add interlocking:
   ```python
   self.content_cb.toggled.connect(lambda checked: self.ignore_date_cb.setEnabled(not checked))
   ```
5. Call `_save_settings()` in `closeEvent()`, `reject()`, and `accept()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -k test_sync_dialog_config_persistence_and_interlock -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/sync_dirs_dlg.py tests/test_sync_dirs.py
git commit -m "feat(sync): add Config persistence, filter history ComboBox and option interlocking"
```

---

### Task 4: Fix UI State Deadlock on Sync Error, Pure State Asymmetric & SyncErrorsDialog

**Files:**
- Modify: `src/atbcmder/ui/sync_dirs_dlg.py:150-180, 1310-1350, 1680-1720`
- Test: `tests/test_sync_dirs.py`

**Interfaces:**
- Consumes: `SyncExecuteWorker`, `_on_sync_finished`, `_on_asymmetric_changed`
- Produces: `SyncErrorsDialog`, deadlock-free button recovery, pure data-driven asymmetric mode toggle

- [ ] **Step 1: Write failing tests for sync error recovery and error dialog**

```python
def test_sync_error_button_recovery_and_errors_dialog(qtbot, twin_dirs, monkeypatch):
    """Test that sync_btn and compare_btn are properly recovered on sync error."""
    left, right = twin_dirs
    (left / "f1.txt").write_text("data")

    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    dlg._on_compare()
    qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

    # Simulate sync error
    dlg.exec_worker = SyncExecuteWorker(dlg.diffs, str(left), str(right))
    dlg.exec_worker.errors = ["Error writing /test/file1: Permission denied", "Error 2: Disk full"]
    dlg._on_sync_finished(False, "Sync failed with errors", 2)

    assert dlg.compare_btn.isEnabled() is True
    assert dlg.stop_btn.isEnabled() is False
    assert dlg.sync_btn.isEnabled() is True
    dlg.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -k test_sync_error_button_recovery_and_errors_dialog -v`
Expected: FAIL if `sync_btn` remains disabled on failure.

- [ ] **Step 3: Implement button recovery, pure state asymmetric & SyncErrorsDialog**

1. Create `SyncErrorsDialog(QDialog)`:
   - Contains a `QListWidget` or read-only `QPlainTextEdit` with all error messages.
   - Contains "Copy All" and "Close" buttons.
2. In `_on_sync_finished(self, success, message, error_count)`:
   - Always re-enable:
     ```python
     self.compare_btn.setEnabled(True)
     self.stop_btn.setEnabled(False)
     self.settings_group.setEnabled(True)
     self.progress_bar.setVisible(False)
     ```
   - Re-evaluate `actionable = [d for d in self.diffs if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH)]` and set `self.sync_btn.setEnabled(len(actionable) > 0)`.
   - If `error_count > 0`, open `SyncErrorsDialog(self.exec_worker.errors, self).exec()`.
3. In `_on_asymmetric_changed`:
   - Eliminate `os.path.lexists(...)`. Use:
     ```python
     asymmetric = self.asymmetric_cb.isChecked()
     updated = []
     for d in self.diffs:
         # Right-only item
         if d.left_size < 0 and not getattr(d, "left_is_dir", False):
             new_op = OP_DELETE_RIGHT if asymmetric else OP_COPY_LEFT
             new_desc = tr("Left missing")
             updated.append(d._replace(operation=new_op, description=new_desc))
         elif (
             d.left_size >= 0
             and d.right_size >= 0
             and d.right_mtime > d.left_mtime
             and d.operation in (OP_COPY_LEFT, OP_DO_NOTHING)
         ):
             new_op = OP_DO_NOTHING if asymmetric else OP_COPY_LEFT
             new_desc = tr("Right is newer (skipped in asymmetric)") if asymmetric else tr("Right is newer")
             updated.append(d._replace(operation=new_op, description=new_desc))
         else:
             updated.append(d)
     self.diffs = updated
     self._apply_display_filter()
     ```
4. In `SyncCompareWorker`:
   - Track `self._scanned_count` and emit `self.progress.emit(tr("Comparing: %s (%d items)") % (rel_path or "/", self._scanned_count))`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -v`
Expected: PASS all tests

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/sync_dirs_dlg.py tests/test_sync_dirs.py
git commit -m "fix(sync): resolve UI state deadlocks, add SyncErrorsDialog, and eliminate disk I/O in asymmetric toggle"
```

---

### Task 5: Full Integration & Regression Verification

**Files:**
- Test: `tests/test_sync_dirs.py`
- Whole suite: `pytest tests/`

- [ ] **Step 1: Run complete sync tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_sync_dirs.py -v`
Expected: All tests PASS with 100% success.

- [ ] **Step 2: Run whole project test suite**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests pass (with at most the single pre-existing known failure noted in AGENTS.md).
