# Issue #165 — Post-split standards & polish (spec)

Scope is limited to the four acceptance criteria of #165 (Epic #156). No new features.

## Decisions
- `error_message` is OS diagnostic text, shown verbatim (not through `tr()`), so no new
  translatable strings are introduced and no locale catalogs need updating.
- `retranslate_ui()` owns all translatable dialog text; `__init__` builds widgets and calls it once.
- Quick View cleanup moves to `FilePanel.closeEvent`, which owns `_quick_view_container`.
- Unknown-command warning fires only when there is no handler; registered stub commands
  keep their existing silent no-op.
- Issue line numbers had drifted; missing annotations were located with an AST scan of the
  listed files. Metaclass/lazy-proxy dunder helpers in `main_window.py` were left alone.

## Task list
- [x] Task 1: `TrashUnavailableDialog` gains `retranslate_ui()` and shows `error_message` as muted, selectable detail text (hidden when empty)
- [x] Task 2: Move Quick View container cleanup from `FileTableView.closeEvent` to a new `FilePanel.closeEvent`
- [x] Task 3: `MainWindow.execute_command` logs `Unknown command: <cmd>` when no handler exists (stub commands stay silent, as before)
- [x] Task 4: Add missing type annotations in the listed post-split files; normalize import order in `upgrade_manager.py`, `main_window_open.py`, `main_window_semantic.py`, `vfs_manager.py`
- [x] Task 5: Regression tests (`tests/test_issue_165_post_split_polish.py`) and full test suite pass
- [x] Task 6: grill-me audit
