# Issue #255 Spec: Temporarily Hide Unimplemented 'Other options' Section in Directory Hotlist Preferences

## Summary
Hide the non-functional **Other options** (`self._group`) section in `DirectoryHotlistPage` until those seven preferences are wired into the hotlist feature, while keeping widget attributes and `atbhotlist.xml` config load/save round-trip compatibility intact.

## Design
1. **`src/atbcmder/ui/options/page_hotlist.py`**:
   - In `DirectoryHotlistPage._build_ui()`:
     - Give `self.editor_group` vertical stretch `1` (`layout.addWidget(self.editor_group, 1)`) and remove awkward trailing stretch gap so the Directory Hotlist editor expands cleanly when `self._group` is hidden.
     - Keep `self._group` and all 7 controls instantiated and wired in `load_settings()` / `save_settings()` so existing `atbhotlist.xml` values are preserved without data loss.
     - Keep `self._group.setEnabled(False)` and hide `self._group` with `self._group.hide()`.
2. **Tests**:
   - Update `tests/config/test_options_apply.py` (`test_hotlist_other_options_disabled_with_tooltip`) to assert `page._group.isHidden() is True`, `not page._group.isEnabled()`, `page._group.toolTip()`, `not page.editor_group.isHidden()`, and `page.list_widget.isEnabled()`.
   - Extend `tests/config/test_page_hotlist.py` to assert `page._group.isHidden() is True` and verify all 7 hidden `hotlist` config keys round-trip through `load_settings()` / `save_settings()` intact.

## Implementation Task List
- [x] Task 1: Update `tests/config/test_options_apply.py` and `tests/config/test_page_hotlist.py` for hidden `Other options` and config round-trip
- [x] Task 2: Hide `self._group` and adjust `editor_group` layout stretch in `src/atbcmder/ui/options/page_hotlist.py`
- [x] Task 3: Verify `ruff` and hotlist/options tests pass and complete `grill-me` audit
