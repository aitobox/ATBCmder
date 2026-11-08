# Plan: Issue #166 — Semantic Lucide File-Type Icons

Spec: `docs/superpowers/specs/issue-166-semantic-lucide-file-icons-spec.md`

## Chunk 1 (TDD)
1. Write `tests/test_fs_icons.py` covering: `_category_for_ext` mapping for each category, `ts` -> code,
   unknown -> default; distinct icons across categories; same `QIcon` instance for `a.zip`/`b.7z`;
   unknown extension never queries `QFileIconProvider`; `_icon_cache_clear()` and
   `invalidate_icon_cache()` empty `_category_icon_cache`; directory still uses the folder icon.
   Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_icons.py -q` -> expect FAIL.
2. Implement maps, `_category_for_ext`, `_category_icon`, and the new `_icon_for_entry` order.
3. Hook `invalidate_icon_cache()` -> `fs_icons.clear_category_icon_cache()`.
4. Re-run new tests -> PASS.

## Chunk 2
5. Update `tests/codereview/20261107_040000/test_panel_performance.py::test_path_icons_do_not_evict_extension_icons`
   to assert against `_category_icon_cache`.
6. Full suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q` -> no regressions.
