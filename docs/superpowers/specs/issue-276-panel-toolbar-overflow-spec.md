# Spec: Dynamic overflow dropdown for FilePanel and embedded viewer panel toolbars (#276)

Parent epic: #273 (step 3 of 3). Builds on the `OverflowController` from #274.

## Design
- **FilePanel classic** (`drive_container`): an `OverflowController` on the drive bar row. The
  drive combo, free-space label, storage meter, loading bar and background-ops strip are pinned
  automatically (non-buttons); the seven shortcut buttons collapse right-to-left into a chevron
  that is the last item of the row.
- **FilePanel stylish** (`_navigation_row`): an `OverflowController` on the navigation row
  replaces the old fixed `width < 560` rule and the hand-built "more" navigation button/menu.
  The breadcrumb bar is pinned; buttons collapse progressively and come back when widened.
  The drive combo width and storage-meter compact mode keep their width-based sizing (they are
  not buttons and do not live in the row).
- Moving buttons between the two hosts on theme switch re-shows them first, so a button the old
  host's controller had hidden is never stranded as "hidden by caller"; both controllers refit.
- Hotlist and history popups anchor to their button when visible, otherwise to the visible
  chevron of the active header, otherwise to the panel's path widgets.
- **Viewer panels**: `PdfPanel`, `ImagePanel` (overlay toolbar), `EpubPanel`, `SimpleEpubPanel`,
  `MarkdownPanel`, `DataPanel` attach an `OverflowController` to their toolbar row. The image
  overlay is sized to `min(natural width, view width - margin)` so the controller can collapse it.
- **Menu labels**: proxy entries for plain buttons prefer the accessible name, then button text
  with real words, then the first tooltip line, so glyph buttons (`◀`, `A-`, `🔄`) and icon-only
  buttons get readable, localized labels.

## Task list
- [x] Task 1: Readable proxy labels for glyph/icon-only buttons (`overflow_items.py`) + test
- [x] Task 2: FilePanel classic + stylish overflow, remove fixed cutoff and old navigation button
- [x] Task 3: Popup anchoring and theme-switch restoration
- [x] Task 4: Viewer panel toolbars (pdf, image, epub, markdown, data)
- [x] Task 5: Tests: header layout narrow/wide, dropdown contents, execution, restore; viewer panels
- [x] Task 6: Full test suite + ruff
- [x] Task 7: Grill audit

## Notes from implementation
- `RowBackend.rebuild` now invalidates the `QLayoutItem` wrappers it reads. PySide keeps those
  wrappers alive after Qt deletes the item (FilePanel moves buttons between layouts on theme
  switch), and a stale wrapper was later handed out for unrelated objects at the same address,
  which broke hundreds of unrelated tests in a full run.
- Verification: full suite 5223 passed / 3 skipped; one fs-model soft-cap timing test failed once
  in the full run and passes in isolation and in the panels domain run; `ruff check src` clean.
