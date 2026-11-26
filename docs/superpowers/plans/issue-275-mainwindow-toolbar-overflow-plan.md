# Plan: #275 MainWindow and window-level toolbar overflow

1. `overflow_toolbar.py`: add `widgets_recreated = Signal()`; emit after `update()` when an
   action was re-inserted. Test in `tests/theme/test_overflow_toolbar.py`.
2. `main_window.py`: create `OverflowController(main_toolbar, pinned=aux widgets)` before
   `ToolbarLayoutController`; connect `widgets_recreated` to `_decorate_toolbar_widgets`.
3. `main_window_toolbar.py`: extract `_decorate_toolbar_widget(action)`; store the item tooltip
   on the action; delete hidden actions on repopulation; skip the chevron action; `refresh()`.
4. `toolbar_layout.py`: accept `overflow`; expanded width over every tracked item; refit overflow.
5. `universal_viewer/dialog.py`, `editor/window.py`, `diff_viewer.py`: attach controllers.
6. Tests: `tests/theme/test_theme_toolbar_layout.py`, `tests/panels/test_main_window_toolbar.py`,
   secondary window test. Verify with the commands in the issue, full suite and ruff.
