# Plan: Issue #206 — Refresh AGENTS.md, regenerate atbcmder.pot, review identical de translations


Spec: `docs/superpowers/specs/issue-206-refresh-agents-md-pot-de-spec.md`

## Chunk 1 — tooling (TDD)
1. Test: `_wrap_row` output for long strings with `\n` at the chunk boundary parses back and has no
   line ending in an odd backslash. Run → fail. Fix `_wrap_row`. Run → pass.
2. Tests for `repair_split_escapes` (round-trip via `parse_po` unchanged) and `add_missing_entries`
   (appends missing, keeps existing/extra, idempotent). Implement `scripts/sync_catalogs.py`.

## Chunk 2 — data
3. Snapshot `parse_po` of every catalog; run `python -m scripts.sync_catalogs`; assert every old
   (msgid, msgstr) pair is still present and `msgfmt -c` passes for every `.po`.
4. `python -m scripts.update_issue206_i18n` for de / zh_CN / zh_TW; recompile.

## Chunk 3 — docs and guards
5. Rewrite AGENTS.md Port Status from `docs/tasks/*` and the source tree.
6. Integrity tests in `tests/codereview/20261113_issue206/test_catalog_integrity.py`.

## Verification
```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q
conda run -n ATBCmder ruff check src scripts tests
```
