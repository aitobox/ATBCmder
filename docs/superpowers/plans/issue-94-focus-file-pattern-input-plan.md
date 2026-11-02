# Implementation Plan: Issue #94 - Focus File Pattern Input by Default in SearchDialog

## Proposed Changes

### 1. `tests/ui/test_search_dlg.py`
- Add `test_search_dlg_default_focus_on_pattern_input(qtbot, tmp_path)`:
  - Instantiate `SearchDialog(str(tmp_path))`.
  - Show the dialog with `dlg.show()`.
  - Assert that `dlg.focusWidget() == dlg.pattern_input` and `dlg.pattern_input.hasFocus()`.
- Add `test_search_dlg_selects_all_pattern_text_on_show(qtbot, tmp_path)`:
  - Set `SearchDialog._last_pattern = "*.log"`.
  - Create and show dialog.
  - Assert that `dlg.pattern_input.selectedText() == "*.log"`.
- Add `test_search_dlg_tab_order(qtbot, tmp_path)`:
  - Assert tab order starts at `pattern_input` -> `regex_cb` -> `path_input`.

### 2. `src/atbcmder/ui/search_dlg.py`
- In `SearchDialog.__init__`:
  - Configure explicit tab order using `self.setTabOrder`.
- Implement `SearchDialog.showEvent(self, event)`:
  - Call `super().showEvent(event)`.
  - Check `self.pattern_input.setFocus()` and `self.pattern_input.selectAll()`.

### 3. Verification
- Run `PYTHONPATH=src python3 -m pytest tests/ui/test_search_dlg.py -v`.
