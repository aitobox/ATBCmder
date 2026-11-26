# Issue #255 Implementation Plan

## Chunk 1: TDD Tests
1. Update `tests/config/test_options_apply.py::test_hotlist_other_options_disabled_with_tooltip` to assert `page._group.isHidden() is True` and `not page.editor_group.isHidden()`.
2. Add `test_page_hotlist_hides_other_options_and_preserves_xml_roundtrip` in `tests/config/test_page_hotlist.py` verifying all 7 hidden keys survive load/save.

## Chunk 2: Implementation
1. Update `src/atbcmder/ui/options/page_hotlist.py` (`layout.addWidget(self.editor_group, 1)` and `self._group.hide()`).

## Chunk 3: Verification
1. Run `conda run -n ATBCmder ruff check src`.
2. Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run --no-capture-output -n ATBCmder python -u -m pytest tests/config/test_page_hotlist.py tests/config/test_options_pages.py tests/config/test_options_apply.py -k "hotlist" -v`.
