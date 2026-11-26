# Spec: Deterministic dropdown overflow on MainWindow and window-level toolbars (#275)

Parent epic: #273 (step 2 of 3). Depends on the reusable controller from #274. Panel and
embedded-viewer toolbars are #276 and out of scope here.

## Design
- `MainWindow.main_toolbar` gets an `OverflowController`. The spacer, `status_bar_widget`
  and `_license_badge` widget actions are **pinned**, so they never collapse into the menu.
  The chevron stays the rightmost item, after the license badge, so the auxiliary widgets
  can never cover it.
- `ToolbarLayoutController` takes the overflow controller. Compact mode for the status widget
  is decided from the width of *all* items (including those currently in the overflow menu,
  measured from the controller's cached widths), so the decision does not oscillate while
  actions are moved in and out. After deciding, it asks the overflow controller to refit
  with the new status widget width.
- Re-inserting a removed action makes `QToolBar` create a brand new `QToolButton`, losing the
  rich tooltip, accessible name and `InstantPopup` mode set in `populate_toolbar`. The
  controller now emits `widgets_recreated` after it re-inserted actions; `MainWindow`
  re-decorates every toolbar button through one shared `_decorate_toolbar_widget` helper.
- `populate_toolbar` also deletes actions that currently live in the overflow menu, never
  deletes the chevron's own action, and calls `refresh()` after repopulating so the fit is
  synchronous.
- `ViewerDialog`, `EditorWindow` and `DiffViewer` toolbars each get an `OverflowController`.
  Plain actions go into the menu as-is; the diff viewer's push buttons and check boxes are
  represented by proxies; its hunk label is pinned automatically.

- The diff viewer's left/right path headers used to force a ~1600 px minimum dialog width
  with long paths, so its toolbar could never get narrow. They now use an `Ignored`
  horizontal size policy (clipped, full path in the tooltip).
- Robustness fix in the controller found while integrating: action add/remove events are
  only *recorded* inside the event filter and handled in the coalesced flush. Dropping
  Python references while `QToolBar.clear()` was still iterating caused intermittent
  segfaults when `MainWindow.retranslate_ui()` repopulated the toolbar twice in a row.
  A synchronous `update()` applies a pending clear first, so cleared actions are never
  re-inserted. `update()` re-attaches the chevron immediately, even while hidden.

## Task list
- [x] Task 1: `widgets_recreated` signal on `OverflowController`
- [x] Task 2: MainWindow integration (pinned aux widgets, decoration helper, repopulation)
- [x] Task 3: `ToolbarLayoutController` coordination with the overflow controller
- [x] Task 4: Viewer, editor and diff viewer toolbars
- [x] Task 5: Tests (narrow/widen main window, menu content incl. nested menus and external tools, re-decoration, secondary windows)
- [x] Task 6: Full test suite + ruff
- [x] Task 7: Grill audit
