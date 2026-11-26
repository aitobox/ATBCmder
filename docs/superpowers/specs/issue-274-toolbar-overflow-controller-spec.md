# Spec: Reusable responsive toolbar overflow controller (#274)

Parent epic: #273 (step 1 of 3). Adoption on concrete toolbars is #275 / #276 and is out of scope here.

## Design
New module `src/atbcmder/ui/overflow_toolbar.py` (controller + button) backed by
`src/atbcmder/ui/overflow_items.py` (item adapters and menu population).

- `OverflowController(container, ...)` manages either a `QToolBar` or a widget whose
  layout is a `QBoxLayout` (horizontal button row).
- Items are collected in their original order. Separators (toolbar separator actions,
  `QFrame` lines in rows) are collapsible; items that cannot be represented in a menu
  (non-button widgets such as line edits, spacers, the status widget) are **pinned** and
  always stay visible. Callers may pin extra items explicitly.
- Fit algorithm: if every item fits, show everything and hide the chevron. Otherwise reserve
  the chevron width and keep the longest prefix of collapsible items that fits; the rest are
  hidden right-to-left. Trailing separators of the visible run are hidden too.
- Hiding strategy:
  - `QToolBar`: overflowing actions are removed from the toolbar and re-inserted at their
    original position when space returns. `QAction.setVisible` is never touched because
    toolbar actions are shared with menus. Measured widths are cached per action and the
    cache is invalidated on font/style/icon-size/tool-button-style/action changes.
  - Row layouts: overflowing widgets are hidden with `setVisible(False)` and remembered, so
    widgets the caller hid on purpose are never re-shown.
- Recalculation triggers: `Resize`, `Show`, `FontChange`, `StyleChange`, `LayoutDirectionChange`,
  `ThemeManager.theme_changed`, action add/remove/change. Updates are guarded against
  re-entrancy and coalesced through a zero-delay timer for structural changes.
- `toolbar.clear()` repopulation: removing the chevron's own action externally means the
  toolbar was cleared, so every action the controller had hidden is forgotten too.
- Chevron: `QToolButton` named `ToolbarOverflowButton`, `InstantPopup`, `»`, always the last
  item; shown only while something is hidden. The `QMenu` is rebuilt on `aboutToShow` from the
  hidden items in original order: actions are added directly (icons, text, tooltips, enabled,
  checkable/checked, submenus and triggers preserved); plain `QAbstractButton`s get a proxy
  action that clicks the real button and mirrors its state; button menus become submenus.
- RTL: the layout mirrors automatically; the chevron uses `«` under right-to-left.
- i18n: tooltip / accessible name via `safe_tr`, `retranslate_ui()`.
- Theming: rules for `#ToolbarOverflowButton` in stylish (token based) and classic/dark/light QSS.

## Task list
- [x] Task 1: Item adapters and menu population (`overflow_items.py`)
- [x] Task 2: Controller + chevron button (`overflow_toolbar.py`)
- [x] Task 3: Theme QSS for the chevron in all themes
- [x] Task 4: i18n strings + catalog sync with real translations
- [x] Task 5: Unit tests (resize hide/restore, menu content/state/triggers, submenus, RTL, large fonts, clear/repopulate)
- [x] Task 6: Full test suite + ruff
- [x] Task 7: Grill audit
