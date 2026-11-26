# Issue #256: Fix Connection Details whitespace for Google Drive / Dropbox

## Problem
`NetworkConnectionForm` (QVBoxLayout: title, separator, form, Advanced group) had no trailing stretch.
When cloud schemes hide most rows and the Advanced group, Qt hands the surplus height to the
`Preferred`-policy title QLabel, which centers "Connection Details" in a tall empty box.
The Private Key row's field is a QHBoxLayout; hiding its child widgets did not hide the row,
so QFormLayout still reserved vertical spacing for it (visible gap above Remote Path).

## Design
- Append `layout.addStretch(1)` to the form's top-level layout: content top-aligned, surplus at
  the bottom above the dialog action bar. Applies to both ConnectionManagerDialog (_EditPanel) and
  NetworkConnectionDialog since both share NetworkConnectionForm.
- In `_on_scheme_changed`, call `form_layout.setRowVisible(key_row_label, is_sftp)` (Qt >= 6.4).
- No new UI strings, so no i18n changes.

## Tasks
- [x] Task 1: Add a failing layout regression test across all 8 schemes (ConnectionManagerDialog + NetworkConnectionDialog)
- [x] Task 2: Add a trailing stretch to NetworkConnectionForm so surplus height goes below the form
- [x] Task 3: Hide the whole Private Key form row (layout field) with QFormLayout.setRowVisible so it leaves no gap
- [x] Task 4: Run vfs + full suite and ruff; visually check the gdrive render offscreen
- [x] Task 5: grill-me audit (other protocols, standalone dialog, sftp key row toggling)
