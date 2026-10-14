# Specification: Reorder OAuth Authorization Button Below Credentials in Network Connection Dialogs

## 1. Background & Problem Statement
In `ConnectionManagerDialog` (`_EditPanel`) and `NetworkConnectionDialog`, when selecting cloud protocols (`gdrive` or `dropbox`), the OAuth authorization row (`OAuth: [Not Authorized] [Log in with Browser...]`) was positioned above the Client ID and Client Secret input fields.

Users configuring Google Drive or Dropbox must first enter their custom or project Client ID and Client Secret (or view the help documentation link to create credentials) before they can click "Log in with Browser..." to initiate the OAuth consent flow. Having the OAuth button above the credentials input fields creates a confusing and backwards user experience.

## 2. Goals & Expected Behavior
1. Reorder the form fields so that for cloud storage providers (`gdrive`, `dropbox`):
   - Label & Protocol
   - Client ID / App Key
   - Client Secret / App Secret
   - Credentials Help Link
   - OAuth Status & "Log in with Browser..." button
   - Account Email (auto-filled on successful OAuth flow)
   - Remote Path
2. Ensure that for standard protocols (`ftp`, `ftps`, `sftp`, `smb`, `webdav`, `webdavs`):
   - Host, Port, Username, and Password remain in standard natural order.
   - Cloud credential fields and OAuth controls are cleanly hidden with zero visual glitches or orphaned blank spacing.
3. Keep layout structure consistent across both `ConnectionManagerDialog` and `NetworkConnectionDialog`.
4. Ensure all user-facing strings maintain full i18n support.

## 3. Technical Design

### 3.1 `src/atbcmder/ui/connection_manager_dialog.py`
In `_EditPanel.__init__`:
- Add `client_id_row_label`, `client_id_edit`
- Add `client_secret_row_label`, `client_secret_edit`
- Add `oauth_help_label`
- Add `oauth_row_label`, `oauth_box` (containing `oauth_status_label` and `oauth_btn`)
- Followed by `user_row_label`, `user_edit` (which serves as Account for cloud, Username for standard protocols)
- Followed by `pass_row_label`, `pass_edit` and other standard protocol fields.

### 3.2 `src/atbcmder/ui/network_connection_dialog.py`
In `NetworkConnectionDialog.__init__`:
- Align the `form.addRow()` order identically:
  - `label_row_label`, `label_edit`
  - `scheme_row_label`, `scheme_combo`
  - `host_row_label`, `host_edit`
  - `port_row_label`, `port_edit`
  - `client_id_row_label`, `client_id_edit`
  - `client_secret_row_label`, `client_secret_edit`
  - `""`, `oauth_help_label`
  - `oauth_row_label`, `oauth_box`
  - `user_row_label`, `user_edit`
  - `pass_row_label`, `pass_edit`
  - `key_row_label`, `key_box`
  - `path_row_label`, `path_edit`
  - `""`, `remember_cb`

### 3.3 Visibility & Scheme Switching
When switching between schemes:
- In `_on_scheme_changed(scheme)`:
  - If `is_cloud`: `host_edit`, `port_edit`, `pass_edit`, `key_edit`, `remember_cb` are hidden (`setVisible(False)`). `client_id_edit`, `client_secret_edit`, `oauth_help_label`, `oauth_box`, `oauth_btn`, `oauth_row_label`, `user_edit`, `path_edit` are shown (`setVisible(True)`).
  - If not `is_cloud`: `client_id_edit`, `client_secret_edit`, `oauth_help_label`, `oauth_box`, `oauth_btn`, `oauth_row_label` are hidden (`setVisible(False)`). Standard fields are shown according to protocol requirements (`sftp` vs others).

## 4. Test & Verification Plan
- Unit test in `tests/test_connection_manager_dialog.py`:
  - Verify relative row positions of `client_id_edit`, `client_secret_edit`, `oauth_help_label`, `oauth_box`, and `user_edit` in `QFormLayout`.
  - Verify visibility toggling when switching between `sftp` and `gdrive`.
- Unit test in `tests/test_network_connection_dialog_cloud.py`:
  - Verify relative row positions in `NetworkConnectionDialog`.
  - Verify existing tests pass without regressions.
