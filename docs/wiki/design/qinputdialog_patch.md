<!-- Source: docs/superpowers/plans/2026-07-12-qinputdialog-patch-plan.md -->

# Global Keyboard Navigation for QInputDialog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ensure `QInputDialog` static methods provide a keyboard-first navigation experience on macOS by forcing non-native dialogs and explicitly applying `StrongFocus` to all child buttons.

**Architecture:** We will monkeypatch the PySide6 `QInputDialog` static methods (`getText`, `getItem`, `getInt`, `getDouble`, `getMultiLineText`) in `src/atbcmder/utils/qmessagebox_patch.py`. The patched methods will temporarily enable `AA_DontUseNativeDialogs`, instantiate a standard `QInputDialog`, configure its properties based on the arguments, apply our deferred strong focus mechanism via `_deferred_apply`, and return the result.

**Tech Stack:** Python 3.12, PySide6

## Global Constraints
- Do not introduce external dependencies.
- Ensure macOS native file dialogs (`QFileDialog`) are unaffected.
- Ensure all tests in `src/atbcmder/tests/` continue to pass.

---

### Task 1: Patch QInputDialog static methods

**Files:**
- Modify: `src/atbcmder/utils/qmessagebox_patch.py`
- Modify: `src/atbcmder/tests/test_dialog_focus.py`

**Interfaces:**
- Produces: Overrides for `QInputDialog.getText`, `QInputDialog.getItem`, `QInputDialog.getInt`, `QInputDialog.getDouble`, `QInputDialog.getMultiLineText`.

- [ ] **Step 1: Write failing tests for QInputDialog**

Modify `src/atbcmder/tests/test_dialog_focus.py` to add tests ensuring `QInputDialog.getText` applies `StrongFocus` to its internal buttons.

```python
from PySide6.QtWidgets import QInputDialog

def test_qinputdialog_getText_has_strong_focus(qtbot, monkeypatch):
    focus_checked = False
    original_exec = QInputDialog.exec
    
    def mock_exec(self):
        nonlocal focus_checked
        # Buttons should have StrongFocus applied
        for btn in self.findChildren(QPushButton):
            assert btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        focus_checked = True
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QInputDialog, "exec", mock_exec)
    QInputDialog.getText(None, "Title", "Label")
    assert focus_checked
```

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_dialog_focus.py -v`
Expected: FAIL due to buttons not having StrongFocus.

- [ ] **Step 3: Write implementation**

Modify `src/atbcmder/utils/qmessagebox_patch.py` to import `QInputDialog` and create patched equivalents. 
Note: Since `QInputDialog` also inherits from `QDialog`, our `QDialog.exec = patched_dialog_exec` will automatically handle `AA_DontUseNativeDialogs` (we should update `is_msgbox` to `is_msgbox_or_input`) and `_deferred_apply`. We just need to implement the Python wrappers for the static methods that instantiate the object and call `.exec()`.

```python
from PySide6.QtWidgets import QInputDialog, QLineEdit
# ... inside patched_dialog_exec ...
    is_msgbox_or_input = isinstance(self, (QMessageBox, QInputDialog))
    if is_msgbox_or_input:
        old_state = app.testAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
        app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True)
# ... restore similarly ...

# --- QInputDialog Patches ---
def custom_get_text(parent, title, label, echo=QLineEdit.EchoMode.Normal, text="", flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setTextValue(text)
    dialog.setTextEchoMode(echo)
    dialog.setInputMethodHints(inputMethodHints)
    
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.textValue(), ok)

def custom_get_item(parent, title, label, items, current=0, editable=True, flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setComboBoxItems(items)
    # Set current item manually
    dialog.setTextValue(items[current] if current < len(items) else "")
    dialog.setComboBoxEditable(editable)
    dialog.setInputMethodHints(inputMethodHints)
    
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.textValue(), ok)

def custom_get_int(parent, title, label, value=0, minValue=-2147483647, maxValue=2147483647, step=1, flags=Qt.WindowType.Widget):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setInputMode(QInputDialog.InputMode.IntInput)
    dialog.setIntValue(value)
    dialog.setIntMinimum(minValue)
    dialog.setIntMaximum(maxValue)
    dialog.setIntStep(step)
    
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.intValue(), ok)

QInputDialog.getText = custom_get_text
QInputDialog.getItem = custom_get_item
QInputDialog.getInt = custom_get_int
```

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_dialog_focus.py -v`
Expected: PASS

- [ ] **Step 5: Run regression tests**

Run: `conda run -n ATBCmder python -m pytest src/atbcmder/tests/ -v`
Expected: All tests PASS.

- [ ] **Step 6: Commit**

```bash
git add src/atbcmder/utils/qmessagebox_patch.py src/atbcmder/tests/test_dialog_focus.py
git commit -m "feat: patch QInputDialog for global keyboard navigation"
```


---

<!-- Source: docs/superpowers/specs/2026-07-12-qinputdialog-patch-design.md -->

# Design Specification: Global Keyboard Navigation for QInputDialog & Dialogs

## 1. Overview
The goal is to ensure that all message boxes and input dialogs in ATBCmder support a keyboard-first operation mode on macOS, without relying on users modifying OS-level Accessibility keyboard settings. 

We previously patched `QDialog` and `QMessageBox`. This specification extends the patch to cover `QInputDialog`, which ATBCmder uses heavily for file renaming, folder creation, and user queries.

## 2. Requirements
- All `QInputDialog` popups must allow Tab/Shift+Tab navigation between input fields and OK/Cancel buttons.
- Esc key must reliably cancel the operation across all dialogs.
- Dialogs must not be hijacked by macOS native "Sheets" (NSAlert), which ignore Qt's keyboard focus policies.
- `QFileDialog` (file picker) must remain native to macOS, as its native capabilities (like Cmd+Shift+G) are highly valued by users.

## 3. Architecture & Implementation
We will extend the existing `src/atbcmder/utils/qmessagebox_patch.py` module to include `QInputDialog` patching.

### 3.1 QInputDialog Patching
Instead of calling the static convenience methods (which invoke native dialogs on macOS), we will intercept `QInputDialog.getText`, `QInputDialog.getItem`, `QInputDialog.getInt`, `QInputDialog.getDouble`, and `QInputDialog.getMultiLineText`. 

The patched methods will:
1. Temporarily enable `Qt.ApplicationAttribute.AA_DontUseNativeDialogs`.
2. Instantiate `QInputDialog` manually as a standard object.
3. Configure it (set title, label, text mode, items, etc.).
4. Allow `QDialog.exec` (which is already patched) to apply `StrongFocus` to buttons on a deferred timer.
5. Execute the dialog.
6. Restore the `AA_DontUseNativeDialogs` attribute.
7. Extract and return the value alongside the accepted status (replicating the API tuple `(value, ok)`).

### 3.2 Custom Dialogs Verification
Custom dialogs (e.g. Multi-Rename, Sync Dirs, Search) already subclass `QDialog`, which we monkeypatched. We will assume these are generally compliant as long as they use standard `QDialogButtonBox` elements. No direct changes to custom dialogs are required unless specifically identified later during testing.

## 4. Dependencies
- No external dependencies required.
- Modifies `src/atbcmder/utils/qmessagebox_patch.py`.


---

