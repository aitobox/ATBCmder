# Spec: Issue #271 — QToolButton dropdown & post-2.9.0 QSS control regressions

## Decisions (autonomous, >=90% confidence)
- All fixes live in the shared `stylish` QSS (`core/theme_styles.py`); `classic`/`dark`/`light`
  themes do not use app-wide QSS, so removing the incomplete inline stylesheet from
  `CopyDialog.queue_tool` is what fixes them (native Fusion split button is used there).
- `::menu-button`, `::menu-arrow` and `::menu-indicator` get explicit themed rules so Qt never
  falls back to its unstyled (black) sub-control rendering.
- Dialog split buttons are targeted with `QDialog QToolButton[popupMode="1"]` (the selector
  Qt documents) and mirror `QPushButton` metrics/states, with a divider before `::menu-button`.
- Only `InstantPopup` (`popupMode="2"`) gets extra right padding: `DelayedPopup` is the default
  mode for every tool button, so padding it would shift all toolbar icons.
- `QPushButton:checked` uses `file_current` / `file_current_text` / `focus` tokens.
- The editable-combo `QLineEdit` reset also covers `:focus`/`:disabled` (those selectors are
  more specific than `QComboBox QLineEdit`).
- `QDateTimeEdit` (covers `QDateEdit`/`QTimeEdit` subclasses) joins input/spin rules, plus
  `::drop-down` for calendar-popup mode.
- Search dialog: content input and case-sensitivity checkbox become separate form rows.

## Task list
- [x] Task 1: Regression tests (QSS rules, CopyDialog split button, checked button, combo line edit, QDateTimeEdit, Search dialog geometry)
- [x] Task 2: Global QSS fixes in `theme_styles.py`
- [x] Task 3: Remove inline stylesheet in `copy_dialog.py`
- [x] Task 4: Split rows in `search_dlg.py`
- [x] Task 5: Full test suite + ruff
- [x] Task 6: grill-me audit
