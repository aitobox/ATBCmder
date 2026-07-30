# Samba / Network Volume Delete (No Trash Confirmation Dialog) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enhance delete operation on Samba/network volumes by accurately detecting "no trash on volume" errors (including Chinese localization) and presenting a confirmation dialog with a "Do the same for all remaining items" checkbox for batch deletion.

**Architecture:** Extend `DeleteWorker._is_trash_unavailable_error()` with localized error patterns; add `_no_trash_apply_all` batch state handling in `DeleteWorker`; update `MainWindow._on_trash_unavailable()` to use a custom dialog with a `QCheckBox` and pass the batch resolution back to `DeleteWorker`.

**Tech Stack:** Python 3.12, PySide6 (Qt6), pytest

## Global Constraints

- Preserve existing signal interfaces (`trash_unavailable = Signal(str, str)`).
- Ensure all user-facing UI text uses `tr(...)` for i18n support.
- All tests must pass using `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`.

---

### Task 1: Extend Error Detection and Batch Resolution in DeleteWorker

**Files:**
- Modify: `src/atbcmder/core/file_ops.py:550-670`
- Test: `tests/test_file_ops_completion.py`

**Interfaces:**
- Consumes: `str(exc)` from `send2trash` or macOS / Linux OS calls
- Produces: `DeleteWorker._is_trash_unavailable_error(exc) -> bool`, `DeleteWorker.resolve_no_trash(resolution: str, apply_to_all: bool = False)`

- [ ] **Step 1: Write failing tests for localized error matching and batch resolution**

Add tests to `tests/test_file_ops_completion.py`:

```python
def test_is_trash_unavailable_error_chinese_macos():
    from atbcmder.core.file_ops import DeleteWorker
    exc1 = RuntimeError("ch.protonmail.desktop.plist: 该宗卷没有废纸篓。")
    exc2 = OSError("Directory has no trash bin / 没有废纸篓")
    assert DeleteWorker._is_trash_unavailable_error(exc1) is True
    assert DeleteWorker._is_trash_unavailable_error(exc2) is True

def test_delete_worker_batch_no_trash_resolution():
    from atbcmder.core.file_ops import DeleteWorker
    worker = DeleteWorker(["/fake/path1", "/fake/path2"], use_trash=True)
    worker.resolve_no_trash("delete", apply_to_all=True)
    assert worker._no_trash_apply_all is True
    assert worker._no_trash_all_resolution == "delete"
```

- [ ] **Step 2: Run tests to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_ops_completion.py -k "test_is_trash_unavailable_error_chinese_macos or test_delete_worker_batch_no_trash_resolution"`
Expected: FAIL (AttributeError or AssertionError)

- [ ] **Step 3: Update DeleteWorker implementation in `src/atbcmder/core/file_ops.py`**

In `DeleteWorker.__init__`:
```python
self._no_trash_apply_all: bool = False
self._no_trash_all_resolution: str | None = None
```

In `DeleteWorker.resolve_no_trash`:
```python
def resolve_no_trash(self, resolution: str, apply_to_all: bool = False) -> None:
    self._no_trash_mutex.lock()
    self._no_trash_resolution = resolution
    if apply_to_all:
        self._no_trash_apply_all = True
        self._no_trash_all_resolution = resolution
    self._no_trash_cond.wakeAll()
    self._no_trash_mutex.unlock()
```

In `DeleteWorker._is_trash_unavailable_error`:
```python
@staticmethod
def _is_trash_unavailable_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    raw_msg = str(exc)
    return (
        ("trash" in msg and ("volume" in msg or "support" in msg or "no trash" in msg))
        or "operation not supported" in msg
        or "废纸篓" in raw_msg
        or "宗卷" in raw_msg
        or "回收站" in raw_msg
    )
```

In `DeleteWorker.run()` loop when `trash_error` occurs:
```python
if trash_error is not None and self._is_trash_unavailable_error(trash_error):
    if self._no_trash_apply_all and self._no_trash_all_resolution:
        resolution = self._no_trash_all_resolution
    else:
        self.trash_unavailable.emit(path, str(trash_error))
        resolution = self._wait_for_no_trash_resolution()

    if self._cancelled or resolution != "delete":
        self._log_result(path, is_directory, LogStatus.INFORMATION if not self._cancelled else LogStatus.ERROR, "Skipped — no trash on volume")
        continue
```

- [ ] **Step 4: Run tests to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_ops_completion.py -k "test_is_trash_unavailable_error_chinese_macos or test_delete_worker_batch_no_trash_resolution"`
Expected: PASS

- [ ] **Step 5: Commit changes**

```bash
git add src/atbcmder/core/file_ops.py tests/test_file_ops_completion.py
git commit -m "feat(file_ops): improve trash unavailable error matching and add batch resolution"
```

---

### Task 2: Create Custom Confirmation Dialog and Wire to MainWindow

**Files:**
- Create/Modify: `src/atbcmder/ui/dialogs/trash_unavailable_dialog.py` or modify `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/ui/main_window.py:2720-2750`
- Test: `tests/test_main_window_i18n.py`

**Interfaces:**
- Consumes: `path: str`, `error_message: str` from `DeleteWorker.trash_unavailable`
- Produces: Dialog execution returning `resolution: str` ("delete" | "skip") and `apply_to_all: bool`

- [ ] **Step 1: Write unit test for TrashUnavailableDialog**

Create/Add test in `tests/test_main_window_i18n.py`:

```python
def test_trash_unavailable_dialog(qtbot):
    from atbcmder.ui.main_window import TrashUnavailableDialog
    dlg = TrashUnavailableDialog("/path/to/test.txt", "No trash on volume")
    qtbot.add_widget(dlg)
    assert dlg.checkbox_apply_all is not None
    assert dlg.checkbox_apply_all.text() != ""
    assert dlg.btn_delete is not None
```

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window_i18n.py -k "test_trash_unavailable_dialog"`
Expected: FAIL (ImportError / AttributeError)

- [ ] **Step 3: Implement TrashUnavailableDialog and update `MainWindow._on_trash_unavailable`**

In `src/atbcmder/ui/main_window.py`:
Define `TrashUnavailableDialog`:
```python
class TrashUnavailableDialog(QDialog):
    def __init__(self, path: str, error_message: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Trash Unavailable"))
        self.resolution = "skip"
        self.apply_to_all = False

        layout = QVBoxLayout(self)
        name = os.path.basename(path)
        lbl = QLabel(
            tr("The volume does not have a Trash (recycle bin).\n\n"
               "\"%s\" will be permanently deleted and cannot be recovered.\n\n"
               "Do you want to permanently delete this item?") % name
        )
        lbl.setWordWrap(True)
        layout.addWidget(lbl)

        self.checkbox_apply_all = QCheckBox(tr("Do the same for all remaining items"), self)
        layout.addWidget(self.checkbox_apply_all)

        btn_box = QDialogButtonBox(self)
        self.btn_delete = btn_box.addButton(tr("Delete"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_cancel = btn_box.addButton(tr("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _on_accept(self) -> None:
        self.resolution = "delete"
        self.apply_to_all = self.checkbox_apply_all.isChecked()
        self.accept()
```

Update `MainWindow._on_trash_unavailable`:
```python
def _on_trash_unavailable(self, path: str, error_message: str) -> None:
    dlg = TrashUnavailableDialog(path, error_message, self)
    dlg.exec()
    if self._op_worker:
        self._op_worker.resolve_no_trash(dlg.resolution, dlg.apply_to_all)
```

- [ ] **Step 4: Run test to verify pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window_i18n.py -k "test_trash_unavailable_dialog"`
Expected: PASS

- [ ] **Step 5: Run all test suite to ensure no regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: ALL PASS (except pre-existing failure)

- [ ] **Step 6: Commit changes**

```bash
git add src/atbcmder/ui/main_window.py tests/test_main_window_i18n.py
git commit -m "feat(ui): add TrashUnavailableDialog with apply to all checkbox for Samba deletion"
```
