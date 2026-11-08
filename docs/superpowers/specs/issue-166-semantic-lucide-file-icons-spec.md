# Spec: Issue #166 — Semantic Lucide File-Type Icons

Base design: `docs/superpowers/specs/2026-11-07-semantic-file-icons-design.md` (approach 1: static
extension map + shared Lucide `QIcon` singletons).

## Decisions (autonomous, >= 90% confidence)
- **Lookup order in `_icon_for_entry`**: directory -> system folder icon (unchanged); known extension ->
  shared category icon from `_category_icon_cache`; extensionless real file -> existing per-path
  `QFileIconProvider` lookup (keeps native icons for e.g. executables / `Makefile`); everything else
  (unknown extension, VFS entries) -> shared `default` category icon (`document-preview`).
- Unknown extensions no longer call `QFileIconProvider` with a dummy file (the root cause of the blank
  sheet icons); zero disk I/O / LaunchServices calls on that path.
- **`ts` conflict**: listed under both Video and Code in the design; mapped to **Code** (TypeScript is far
  more common in a developer file manager than MPEG transport streams). `.m2ts`/`.mts` stay Video.
- Icons are rendered once per category via `ui.utils.lucide_icon(name, 16)` (16 px at 1x/2x/3x).
  If an SVG is missing, fall back to the system default file icon (never a null icon).
- **Theme switch**: `_icon_cache_clear()` clears `_category_icon_cache`; `ui.utils.invalidate_icon_cache()`
  (called by `ThemeManager` on theme apply and by `MainWindow` on `PaletteChange`) now also clears the
  category cache so the next paint re-renders with the current tint.
- No user-facing strings are added, so no i18n changes are required.

## Edge cases
- Mixed-case extensions (`.ZIP`): `FileEntry.ext` is already lower-cased; lookup lower-cases defensively.
- Thumbnail mode: unaffected (thumbnails still override the type icon).
- `.app` bundles are directories on macOS and keep the folder icon.

## Task list
- [x] Task 1: Extension -> category map and category -> Lucide asset map in `core/fs_icons.py`
- [x] Task 2: Unit tests (category mapping, distinct icons, singleton identity, cache invalidation, fallbacks)
- [x] Task 3: Category singleton cache wired into `_icon_for_entry` and `_icon_cache_clear`
- [x] Task 4: Theme invalidation hook in `ui.utils.invalidate_icon_cache`
- [x] Task 5: Update existing icon-cache test for the new cache, full test suite pass
- [x] Task 6: grill-me audit
