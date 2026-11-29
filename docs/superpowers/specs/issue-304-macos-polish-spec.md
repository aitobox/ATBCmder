# Issue #304 — macOS-native UI polish checklist

Parent Epic: #297 (Step 7 of 7). Low priority; items are partly opportunistic.

## Done in this batch
- **Menu mnemonics**: all top-level menu titles of the main window and the editor window
  drop `&` (macOS shows no mnemonics; "File/Mark/Commands" already had none). New msgids
  "Show", "Tabs", "Favorites" reuse each catalog's existing translation with the mnemonic
  removed (`scripts/translations_macos_native_ui.py`), with curated fixes where the old
  translation was poor (ar, bg, de, it, ro, sr, sr@latin, zh_TW); de "Edit" lost its
  embedded mnemonic. The tutorial engine looks up the new titles.
- **fn hint**: the F-key button bar tooltips already show "F3 / Fn+F3" on macOS
  (`tooltip_registry._function_key_shortcut`); now covered by a test.
- **Hard-coded colours (opportunistic)**: in files this Epic already touched, the fixed
  macOS system blues (#007AFF / #0A84FF / #0062CC) now use the user's accent
  (`accent_fill` / `accent_text` / `accent_pressed` in `ui/theme_binding`): breadcrumb bar,
  tutorial card and welcome dialog, e-mail viewer, PDF page spin box, pagination capsule,
  playlist popup. #300 covered the other touched files. Content colours (slide/EPUB
  rendering) and the queue's "running" status colour stay as they are.

- **Margins → spacing tokens (on-scale values, follow-up PR)**: `theme_metrics` gains
  `space(step)`, `insets(...)` (CSS-style 1/2/4 steps in Qt's left, top, right, bottom order)
  and a `none` step. Every `setContentsMargins` / `setSpacing` literal in `ui/` whose values
  are all on the 4-point scale (0, 2, 4, 6, 8, 12, 16, 24) now uses them: 235 call sites in
  66 files, with no visual change. `(0, 0, 0, 0)` and `setSpacing(0)` stay literal;
  `code_viewer.py` is skipped because it binds a local named `space`.

- **Off-scale margins (visual review, follow-up PR)**: the scale gains `window` (20 px, the
  standard macOS window content margin) for dialog edges. The remaining 72 literals snap to
  the nearest step, with ties going to the tighter one: 10 → 8, 14 → 12, 18 → 16, 3 → 2,
  5 → 4, 15 → 16, 28/32 → 24. 1 px values (borders, hairline gaps) stay literal. Offscreen
  before/after screenshots of 33 widgets showed only small shifts (at most 14 px), except
  one real problem: the System Monitor's storage table had a Stretch mount-point column
  that collapsed to 16 px once the card was narrower than its other columns. That column
  now sizes to its contents, and the usage gauge (last column) takes the spare width. A
  test rejects any new off-scale layout literal in `ui/`.

## Not done (needs new artwork)
- **@2x PNG icons**: the 24×24 legacy fallbacks need new @2x artwork or SVG replacements;
  upscaling would only blur them.

## Tasks
- [x] Menu title mnemonics consistent (none) + translations
- [x] fn hint verified and tested
- [x] Accent blues in touched files follow the system accent
- [x] On-scale margins and spacing use the tokens
- [x] Off-scale margins (visual review)
- [ ] @2x / SVG for legacy PNG icons (needs artwork, follow-up)
