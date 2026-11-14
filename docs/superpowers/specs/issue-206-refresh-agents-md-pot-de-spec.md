# Spec: Issue #206 — Refresh AGENTS.md, regenerate atbcmder.pot, review identical de translations

Parent epic: #197 (Step 9 of 11). Scope is limited to this issue's acceptance criteria.

## Findings (2026-11-13)
- `AGENTS.md` "Port Status" still lists ~20 implemented domains (network VFS, elevation, diff,
  hotkey/toolbar editors, i18n, thumbnails, ...) as not implemented and says "33 test files".
- The regenerated template differs from the committed `atbcmder.pot` by 4 added / 3 removed msgids,
  but the real gap is in the catalogs: every `.po` is missing 13–69 template msgids
  (editor toolbar shortcut labels, network dialog, split/link, cleanup, status bar), so those
  strings show in English at runtime.
- All 31 `.po` files (3–10 entries each) are rejected by GNU `msgfmt`/`msgmerge`
  ("end-of-line within string"): `scripts/mine_translations._wrap_row` cut the escaped body every
  64 characters and could split a `\n`/`\"` escape across two lines. The in-repo compiler
  (`scripts/compile_mo.py`) tolerates this, so the `.mo` files are correct; only standard
  tooling is broken.
- `de` has 159 msgstr == msgid entries. Most are legitimately identical (command identifiers,
  units, `OK`, `Status`, `Filter`, ...); about 17 are untranslated English.

## Design
1. Fix `_wrap_row` so a chunk never ends inside an escape sequence.
2. New `scripts/sync_catalogs.py`:
   - `repair_split_escapes(text)`: line-level repair that joins a string line ending in an odd
     number of backslashes with the following continuation line. Parsed values are unchanged.
   - `add_missing_entries(po_text, pot_entries, translations)`: appends template msgids that a
     catalog lacks (translated when a translation is supplied, else empty). Never removes or
     rewrites existing entries, so no translation is lost (`msgmerge` would obsolete ~100
     runtime-used extra entries per catalog, so it is deliberately not used).
   - CLI: regenerate the `.pot`, repair + merge every `.po`, recompile `.mo`.
3. `scripts/update_issue206_i18n.py`: de translations for its 53 missing msgids and 17
   untranslated identical entries; zh_CN / zh_TW for their 13 missing msgids. Other locales get
   empty entries (English fallback, unchanged runtime behaviour) for a later translation pass.
4. Refresh `AGENTS.md` Port Status and test notes to match the code.
5. Guard tests in `tests/codereview/20261113_issue206/`.

## Task checklist
- [ ] Task 1: Fix `_wrap_row` escape splitting (+ test)
- [ ] Task 2: `scripts/sync_catalogs.py` repair + merge helpers (+ tests)
- [ ] Task 3: Regenerate `.pot`, repair and merge all `.po`, recompile `.mo`; verify no translation lost
- [ ] Task 4: Review identical `de` entries; add de / zh_CN / zh_TW translations
- [ ] Task 5: Refresh `AGENTS.md` Port Status and test notes
- [ ] Task 6: Catalog integrity tests (GNU-parsable, template ⊆ catalogs, source ⊆ template)
- [ ] Task 7: Full test suite + ruff; grill-me audit
