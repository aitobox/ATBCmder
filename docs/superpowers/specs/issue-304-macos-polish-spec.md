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

## Not done (needs a design decision or new artwork)
- **Margins → spacing tokens**: the tokens exist (#301). Values already on the scale could
  be swapped mechanically without visual change, but the off-scale values (3, 5, 10, 14, 18,
  20) need a visual review; left for opportunistic moves.
- **@2x PNG icons**: the 24×24 legacy fallbacks need new @2x artwork or SVG replacements;
  upscaling would only blur them.

## Tasks
- [x] Menu title mnemonics consistent (none) + translations
- [x] fn hint verified and tested
- [x] Accent blues in touched files follow the system accent
- [ ] Margins to spacing tokens (opportunistic, follow-up)
- [ ] @2x / SVG for legacy PNG icons (needs artwork, follow-up)
