# Plan: Issue #274 toolbar overflow controller

Spec: `docs/superpowers/specs/issue-274-toolbar-overflow-controller-spec.md`

1. Write `tests/theme/test_overflow_toolbar.py` covering QToolBar and row backends (fails: module missing).
2. Implement `src/atbcmder/ui/overflow_items.py` (adapters, menu population).
3. Implement `src/atbcmder/ui/overflow_toolbar.py` (controller, chevron, triggers).
4. Add `#ToolbarOverflowButton` rules to `core/theme_styles.py` and `core/theme_manager.py` templates.
5. Run `python -m scripts.sync_catalogs`, fill translations for new msgids in every catalog.
6. Verify: `pytest tests/theme tests/panels/test_main_window_toolbar.py`, full suite, `ruff check src`.
