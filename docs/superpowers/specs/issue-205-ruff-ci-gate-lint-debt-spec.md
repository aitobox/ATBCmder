# Spec: Issue #205 — Ruff CI gate and real-error lint debt

## Context
CI runs pytest only; `pyproject.toml` has no ruff config. Baseline (ruff 0.17.2,
`ruff check src --select F,E9,B023`): 279 F401, 22 F821, 16 F841, 2 B023, 2 F811.
`core/` + `vfs/` contain 81 `try/except/pass` blocks (S110).

## Decisions (autonomous, >= 90% confidence)
- Gate selection is exactly what the issue asks for: `F`, `E9`, `B023` on `src/`.
  Blind `except Exception` (BLE001, 546 sites) is **not** gated: out of scope and
  mostly intentional UI-resilience handlers; triage is limited to S110 in core/vfs.
- `[tool.ruff]` in `pyproject.toml`: `target-version = "py312"`, `src = ["src"]`,
  `lint.select = ["F", "E9", "B023"]`. Tests are not linted by the gate (scope: `src`).
- F821 fixes: real imports for stdlib/always-present Qt modules (`Any`, `QEvent`,
  `QShowEvent`); `TYPE_CHECKING` imports for optional modules (`QtMultimedia`,
  `QtWebEngine*`). Annotations are already strings or `from __future__` — verified per file.
- F401: re-export shims (`__init__.py`, modules whose names are imported elsewhere
  by `from x import name`) keep imports with explicit `# noqa: F401`. Import-time
  side-effect / availability probes keep imports with `# noqa: F401` + reason.
  Everything else is removed. A grep across `src/` and `tests/` verifies no removed
  name is imported from the module that lost it (and `monkeypatch`/`patch` targets).
- F811: remove the redundant module-level `import stat` shadowed by a method `stat`.
- B023: bind the loop variable as a default argument.
- F841: remove the dead assignment (keep the call if it has side effects).
- S110 in core/vfs: replace `pass` with `logger.debug(...)` where a failure is
  diagnostically interesting; otherwise keep `pass` with a one-line justification
  comment (best-effort cleanup, optional probe, etc.). Narrow nothing behaviorally.
- CI: add a `Lint (ruff)` step before pytest: `pip install ruff==0.17.2` and
  `ruff check src`. No new user-visible text → no i18n changes.

## Task list
- [x] Task 1: Add `[tool.ruff]` config and CI ruff step
- [x] Task 2: Fix F821 (imports / TYPE_CHECKING) and F811
- [x] Task 3: Fix B023 closures and F841 unused variables
- [x] Task 4: Remove unused imports, keep re-exports with `# noqa: F401`
- [x] Task 5: Triage `try/except/pass` in core/ and vfs/ (debug log or justification)
- [x] Task 6: Regression test asserting `ruff check src` is clean + full pytest pass
- [x] Task 7: grill-me audit

## Outcome notes
- F821 uncovered a real runtime bug: `epub_panel.py` raised `NameError` at import
  whenever Qt WebEngine was enabled (`ATBCMDER_ENABLE_WEBENGINE=1`), because the
  WebEngine classes were bound only inside the availability probe. Fixed and covered
  by `tests/codereview/20261113_issue205/test_epub_webengine_import.py`.
- B023 in `ui/archive_dlg.py`: the callback is now defined per file inside the loop
  (a default argument at the old location would have captured a stale/undefined name).
- F401: 9 intentional imports kept with `# noqa: F401` (command registration side
  effect, optional-dependency probes, names patched/imported by tests).
- S110 (core/vfs, 81 sites): 28 now `logger.debug(..., exc_info=True)`; 53 keep
  `pass` with a one-line justification comment.
