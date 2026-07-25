# Uniform File View Background Design

## Goal
Remove alternating row background colors (zebra striping) from the file panel's table view (`FileTableView`), ensuring a clean and uniform base background (white in light mode) across all file items, while highlighting a file item only when it gains focus (`is_act`) or selection (`is_sel`).

## Proposed Changes

### `src/atbcmder/ui/file_panel.py`
- Modify `FileTableView.__init__`:
  - Change `self.setAlternatingRowColors(True)` to `self.setAlternatingRowColors(False)`.

### `src/atbcmder/core/fs_model.py`
- Retain existing `Qt.ItemDataRole.BackgroundRole` behavior in `FileSystemModel.data`:
  - Active focused row (`is_act`): returns `#EAEDED` (light mode) or `#2C3E50` (dark mode).
  - Selected row (`is_sel`): returns `#D35400` / `#BA4A00` or `#E67E22` / `#CA6F1E`.
  - Non-active, non-selected row: returns `None`, allowing Qt to render the uniform base background.

## Verification Plan

### Automated Tests
- Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py`
- Add test assertion `assert view.alternatingRowColors() is False` in `test_file_panel.py`.
