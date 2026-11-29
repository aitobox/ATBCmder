# Issue #303 — Accessibility baseline for VoiceOver and keyboard-only use

Parent Epic: #297 (Step 6 of 7).

## Design
`ui/accessibility.py` fills gaps without overriding deliberate choices:
- `name_icon_buttons(root)`: icon-only buttons (no letters/digits in their text, e.g. "…" or
  an emoji) get an accessible name from the rich tooltip title, tooltip or status tip; "…"
  buttons are named "Browse..." and QToolBar's overflow chevron "More toolbar buttons"
  (existing msgids). Auto-assigned names are remembered and refreshed on the next pass;
  names set by the owner are kept. Qt's table corner buttons are skipped.
- `link_label_buddies(root)`: "Caption:" labels get the next input in their layout as buddy
  (form, grid and box layouts); captions next to read-only values are left alone.
- `apply_visual_tab_order(root)`: Tab chain in reading order (rows top to bottom, then left
  to right).

Where it runs:
- Every `QDialog` on show/exec (the existing `QDialog.show`/`exec` patch), which covers the
  ten dialogs: copy/move, paste-rename, multi-rename, search, options, properties,
  connection manager, sync dirs, pack. Delete confirms through `QMessageBox`, which is
  already native. Search keeps its explicit pattern-first tab order.
- `MainWindow`, `ImageViewerDialog` and `UniversalViewerDialog` (also on panel switch).
- Options orders the visible page's Tab chain on show and on every page switch; the page
  scroll areas no longer take focus.

Keyboard reach: image viewer, PDF panel and pagination capsule controls change from
`NoFocus` to `TabFocus` (reachable with Tab, clicking still leaves focus on the content).

No new UI strings.

## Tasks
- [x] Accessibility helpers and hooks
- [x] Buddies and icon-only names for the ten dialogs, main window and viewers
- [x] Visual tab order in Options pages
- [x] Viewer and PDF controls reachable by keyboard
- [x] Tests: tests/theme/test_accessibility_baseline.py
