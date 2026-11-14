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
- [ ] Task 1: Add `[tool.ruff]` config and CI ruff step
- [ ] Task 2: Fix F821 (imports / TYPE_CHECKING) and F811
- [ ] Task 3: Fix B023 closures and F841 unused variables
- [ ] Task 4: Remove unused imports, keep re-exports with `# noqa: F401`
- [ ] Task 5: Triage `try/except/pass` in core/ and vfs/ (debug log or justification)
- [ ] Task 6: Regression test asserting `ruff check src` is clean + full pytest pass
- [ ] Task 7: grill-me audit
