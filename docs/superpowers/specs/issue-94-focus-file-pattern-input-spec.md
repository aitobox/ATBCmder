# Specification: Issue #94 - Focus File Pattern Input by Default in SearchDialog

## Background & Problem
When users open the Search Dialog (`SearchDialog`, via `Ctrl+F`, `Cmd+F`, or `cm_Search`), focus currently defaults to the directory path input (`self.path_input`) because it is the first widget added in the form layout.
In practical dual-panel file management workflows (and adhering to Double Commander's Pascal behavior in `frmFindDlgShow`), the active directory is already pre-filled. The user's primary and immediate intent is to type the file name mask/pattern (e.g., `*.py`, `test`). Requiring a Tab key press or mouse click interrupts the keyboard flow.

## Requirements
1. **Default Focus**:
   - When `SearchDialog` is shown (via `show()` or `exec()`), focus must be placed immediately on `self.pattern_input`.
   - `self.pattern_input.selectAll()` must be called so any existing or remembered pattern is highlighted, allowing immediate replacement by typing or retention by pressing Enter/arrows.
2. **Tab Order**:
   - Establish a logical tab traversal order:
     `pattern_input` -> `regex_cb` -> `path_input` -> `browse_btn` -> `content_input` -> `case_sensitive_cb` -> `min_size_spin` -> `max_size_spin` -> `days_spin` -> `search_btn` -> `deep_scan_btn` -> `results_list` -> `view_btn` -> `edit_btn` -> `go_to_btn` -> `feed_to_listbox_btn`.
3. **Double Commander Compatibility**:
   - Aligns with `.doublecmd/src/fFindDlg.pas` (`cmbFindFileMask.SelectAll; cmbFindFileMask.SetFocus;`).
4. **Testing**:
   - Add unit tests verifying `SearchDialog` default focus on `pattern_input`.
   - Test text selection on dialog open.
   - Test that tab order navigates as expected.
