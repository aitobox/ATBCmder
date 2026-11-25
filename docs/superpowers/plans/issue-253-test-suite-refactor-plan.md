# Issue #253 — Implementation Plan (PR 1)

Spec: [`issue-253-test-suite-refactor-spec.md`](../specs/issue-253-test-suite-refactor-spec.md)

Common commands:

```bash
PYTEST='QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest'
```

## Chunk A — Decouple before moving (Tasks 1–3)

1. Baseline: run the full suite with `--junitxml` and keep the collected count and the failing node IDs.
2. Add `tests/_paths.py`. Rewrite every `Path(__file__).resolve().parents[N]`,
   `Path(__file__).parent(.parent)` and `os.path.dirname(os.path.abspath(__file__))` that
   targets the repo/tests tree to use the constants. Verify: grep finds no such patterns left;
   the touched files pass.
3. Move `MockVFS` (from `test_network_transfer.py`) and `ContentVFS` (from
   `test_network_transfer_safety.py`) into `tests/vfs/_helpers.py`, and re-import them in the
   original modules. Verify: grep finds no `from tests.test_` imports; the three files pass.

## Chunk B — Go tests and the domain move (Tasks 4–6)

4. `git mv` the 5 `.go` files to their packages. Delete the overlay wrappers (keep the
   binary test in `test_status_regressions.py`). Verify: `go vet ./... && go test ./...`
   in `src/atbsys-bridge`.
5. Run the migration script (explicit per-file map, collision checks). Remove `tests/ui/`,
   `tests/codereview/`, `tests/tmp/` and `src/atbcmder/tests/`. Verify: `pytest --collect-only -q`
   count equals the baseline minus the removed overlay tests.
6. Merge any unique assertions from `test_tree_model_scratch.py` into `test_tree_model.py`,
   then delete the scratch file.

## Chunk C — Infrastructure and governance (Tasks 7–10)

7. In `pyproject.toml`, add `--strict-markers`, the 8 markers, and `pytest-cov>=5.0.0` in the
   test extra. In `conftest.py`, return early from the Qt-heavy autouse fixtures when no
   `QApplication` exists.
8. `scripts/ATBCmder_test.sh`: `TEST_DIR="$(mktemp -d)"` plus a `trap` cleanup.
9. `tests/packaging/test_test_suite_hygiene.py` guards against: a `tests/codereview/` dir,
   `test_*.py` at the root, `tests/ui/`, files outside the 13 domains, new
   `test_batch*/test_issue*/test_p[01]_*` files (frozen allowlist), `__file__`-relative repo
   paths, and `from tests.test_*` imports.
10. Add `tests/README.md` and refresh the test section of `AGENTS.md`.

## Chunk D — Verification (Task 11)

Run the full suite with junitxml and diff it against the baseline (count and failure set).
Then run `ruff check src`, `go vet ./...` and `go test ./...`.
