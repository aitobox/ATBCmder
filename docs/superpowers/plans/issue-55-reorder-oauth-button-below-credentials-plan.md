# Implementation Plan: Reorder OAuth Button Below Credentials

## Task 1: Update Tests to Assert New Form Row Ordering (TDD)
- **Files**: `tests/test_connection_manager_dialog.py`, `tests/test_network_connection_dialog_cloud.py`
- **Action**: Add test functions asserting that:
  - In `ConnectionManagerDialog`:
    - Row index of `client_id_edit` < `client_secret_edit`
    - Row index of `client_secret_edit` < `oauth_help_label`
    - Row index of `oauth_help_label` < `oauth_box`
    - Row index of `oauth_box` < `user_edit`
  - In `NetworkConnectionDialog`:
    - Row index of `client_id_edit` < `client_secret_edit`
    - Row index of `client_secret_edit` < `oauth_help_label`
    - Row index of `oauth_help_label` < `oauth_box`
    - Row index of `oauth_box` < `user_edit`
- **Verification**: Run tests with `PYTHONPATH=src python3 -m pytest tests/test_connection_manager_dialog.py tests/test_network_connection_dialog_cloud.py` and confirm failure (RED).

## Task 2: Implement Layout Reordering in `ConnectionManagerDialog`
- **File**: `src/atbcmder/ui/connection_manager_dialog.py`
- **Action**: In `_EditPanel.__init__`, reorganize `form.addRow(...)` calls so `client_id`, `client_secret`, and `oauth_help_label` are added before `oauth_box`, and `oauth_box` is added before `user_edit`.
- **Verification**: Run `tests/test_connection_manager_dialog.py` and confirm passes.

## Task 3: Implement Layout Reordering in `NetworkConnectionDialog`
- **File**: `src/atbcmder/ui/network_connection_dialog.py`
- **Action**: In `NetworkConnectionDialog.__init__`, reorganize `form.addRow(...)` calls to match the exact same structure.
- **Verification**: Run `tests/test_network_connection_dialog_cloud.py` and confirm passes.

## Task 4: Full Test Suite Verification & Clean Up
- **Action**: Run repository tests `PYTHONPATH=src python3 -m pytest tests/test_connection_manager_dialog.py tests/test_network_connection_dialog_cloud.py` and other relevant UI tests to ensure 100% pass without regressions.
