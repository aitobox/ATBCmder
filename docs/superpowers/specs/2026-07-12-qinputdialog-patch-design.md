# Design Specification: Global Keyboard Navigation for QInputDialog & Dialogs

## 1. Overview
The goal is to ensure that all message boxes and input dialogs in Double Commander support a keyboard-first operation mode on macOS, without relying on users modifying OS-level Accessibility keyboard settings. 

We previously patched `QDialog` and `QMessageBox`. This specification extends the patch to cover `QInputDialog`, which Double Commander uses heavily for file renaming, folder creation, and user queries.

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
