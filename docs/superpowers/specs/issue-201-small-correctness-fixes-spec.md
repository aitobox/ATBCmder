# Issue #201 — Small correctness fixes (spec)

Parent epic: #197 (step 4 of 11). Blocks #205 (ruff CI gate) — not implemented here.

## Fixes
1. **Source-AST NameError** (`plugins/dsx/source_ast.py`): the `SyntaxError` / generic handlers log
   `path`, which is undefined. Use `filepath`; the generator logs a warning and yields nothing.
2. **Uninstall partial success** (`ui/system_tools/uninstall_panel.py`): in the sandboxed path the app
   bundle is already in the Trash when remnant cleanup is attempted. If cleanup fails to start, or
   finishes with an error (completion signal or bridge error), the panel now reports *partial* success (app in Trash, remnants left),
   keeps the preview and, when the single-use plan was not consumed (cleanup never started), leaves
   "Delete Remnants Only" available; otherwise it asks for a fresh scan. This replaces reporting the whole
   uninstall as failed. A `_app_trashed` flag tracks this state for the asynchronous completion.
   The audit log records the operation with `success=False`.
3. **Multi-rename range tags** (`ui/multi_rename.py`): `parse_slice` receives an explicit
   prefix -> text mapping (`{"N": name, "E": ext}`) instead of guessing from `text == orig_name`.
   `[N..]` and `[E..]` tags (including bare `[N]`/`[E]`) are expanded in one regex pass in both
   templates, so `txt.txt` with `[E1-2]` gives `tx` and tag-like text inside an original filename
   (e.g. `a[E1][N].txt`) is never re-expanded.
4. **Dead duplicates**: remove the shadowed duplicate methods (`cmd_ToggleBetweenPanels`,
   `cmd_SetFileProperties`, `ReplaceBar.retranslate_ui`), repeated dict keys (keeping the value
   that currently wins), and redundant local re-imports, so `ruff --select F811,F601` is clean with
   no behaviour change.

## Decisions
- Duplicate dict keys: keep the effective (last) value — `cm_MarkUnmarkAll` stays "Deselect All Items".
- New strings translated for all locales via `scripts/update_issue201_i18n.py`; `.mo` recompiled.

## Task list
- [x] Task 1: Fix `source_ast` NameError + test
- [x] Task 2: Uninstall partial-success reporting + tests + translations
- [x] Task 3: `parse_slice` explicit prefix + tests
- [x] Task 4: Remove duplicate definitions/keys/imports; ruff F811,F601 clean
- [ ] Task 5: Full test suite, no new failures
- [ ] Task 6: Self-audit (grill) and review
