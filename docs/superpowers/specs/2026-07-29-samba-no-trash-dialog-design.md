# Design Document: Samba / Network Volume Delete (No Trash Confirmation Dialog)

## Overview
When deleting files on Samba, SMB, or other network volumes that do not support a Trash / Recycle Bin, attempting to move files to Trash raises platform-specific or localized error messages (e.g. `"该宗卷没有废纸篓。"` on macOS Chinese locale). Currently, ATBCmder fails to detect this localized error, resulting in raw error dialogs. Furthermore, when deleting multiple files on such volumes, users are prompted repeatedly without an option to apply the choice to all remaining items.

This feature improves the delete operation by:
1. Expanding the error matching logic to recognize localized "no trash on volume" errors (including Chinese macOS and Linux/Windows message variants).
2. Updating the confirmation dialog to prompt `"该文件系统没有回收站，要直接删除吗？"` (The volume does not have a Trash, delete directly?).
3. Adding a "Do the same for all remaining items" (`"为所有项目执行相同操作"`) checkbox to the confirmation dialog so users can batch-delete without repeated confirmations.

## Proposed Architecture & Changes

### 1. Core Logic (`src/atbcmder/core/file_ops.py`)
- **Error Detection (`DeleteWorker._is_trash_unavailable_error`)**:
  - Enhance `_is_trash_unavailable_error(exc: Exception)` to match localized phrases such as `"废纸篓"`, `"宗卷"`, `"no trash"`, `"does not support trash"`, `"not supported"`.
- **Batch Resolution State in `DeleteWorker`**:
  - Add `self._no_trash_apply_all: bool = False` and `self._no_trash_all_resolution: str | None = None`.
  - In `DeleteWorker.resolve_no_trash(resolution: str, apply_to_all: bool = False)`:
    - Save `_no_trash_apply_all` and `_no_trash_all_resolution`.
  - In `DeleteWorker.run()`:
    - Before emitting `trash_unavailable`, check if `self._no_trash_apply_all` is True.
    - If True, immediately use `self._no_trash_all_resolution` ("delete" or "skip") for the current item without waiting for UI prompt.

### 2. UI Confirmation Dialog (`src/atbcmder/ui/main_window.py` or dedicated dialog)
- Update `_on_trash_unavailable(path: str, error_message: str)` in `MainWindow` (or create a helper dialog `TrashUnavailableDialog`):
  - Layout: `QVBoxLayout` with Message label, `QCheckBox` ("为所有项目执行相同操作" / `tr("Do the same for all remaining items")`), and Button Box ("直接删除" / `Delete` vs "取消" / `Cancel`).
  - Pass user choice ("delete" or "skip") and `apply_to_all` state to `self._op_worker.resolve_no_trash(choice, apply_to_all)`.

### 3. Internationalization (i18n)
- Wrap all UI strings with `tr()`:
  - `"该文件系统没有回收站，要直接删除吗？"` / `tr("The volume does not have a Trash (recycle bin).\nDo you want to permanently delete this item?")`
  - `"为所有项目执行相同操作"` / `tr("Do the same for all remaining items")`
  - `"直接删除"` / `tr("Delete Directly")`
  - `"取消"` / `tr("Cancel")`

## Verification Plan
1. Unit tests for `DeleteWorker._is_trash_unavailable_error` with Chinese and English error messages.
2. Unit tests for `DeleteWorker` batch no-trash resolution logic with `apply_to_all=True`.
3. UI dialog tests for `TrashUnavailableDialog` button states and checkbox signal propagation.
