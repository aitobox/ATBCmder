# Issue #253 — Test Suite Refactor (PR 1: structure and governance)

Design reference: [`2026-11-25-test-suite-refactoring-design.md`](2026-11-25-test-suite-refactoring-design.md).

## Scope

The design doc plans one PR per phase. This first PR delivers the **structural** phases
(0, 1, 2) and the **governance** part of Phase 5, because every later phase depends on
the new layout. Phases 3–4 (decomposing batch/audit catch-all files, deduplication,
tests for the 22 untested modules, the VFS contract suite, E2E workflows) and the rest
of Phase 5 (`time.sleep` removal, `unittest.TestCase` conversion, `ruff check tests`)
stay open on #253 for follow-up PRs.

### Invariant

Moving tests must not change what runs or what passes. The collected test count may drop
only by the overlay-wrapper tests that `go test ./...` now runs natively, and the set
of failing tests must equal the pre-refactor baseline. No new `skip` or `xfail` markers.

## Decisions

| Topic | Decision | Rationale |
|---|---|---|
| Domain packages | 13 directories, each with an empty `__init__.py` | `--import-mode=importlib` already tolerates duplicate basenames. `__init__.py` makes `tests.vfs._helpers` importable as a regular package. |
| Path constants | `tests/_paths.py` (`TESTS_ROOT`, `REPO_ROOT`, `SRC_ROOT`, `ATBCMDER_ROOT`, `LOCALE_DIR`, `SCRIPTS_DIR`, `BRIDGE_DIR`) | Files can move between directories without breaking path resolution. |
| `__file__` of a *source* module | Left alone (e.g. `Path(image_editor_mod.__file__)`) | It does not depend on where the test file lives. |
| Shared fakes | `MockVFS` and `ContentVFS` move to `tests/vfs/_helpers.py` | Removes the 2 `from tests.test_* import` cross-test imports. `tests.conftest` imports are allowed (it is not a test module). |
| Go audit tests | Moved into their real packages under `src/atbsys-bridge/` | CI already runs `go test -v ./...`. The `-overlay` Python wrappers become redundant. |
| Overlay wrappers | `test_uninstall_review_regressions.py` and `test_go_app_review.py` deleted; `test_status_regressions.py` keeps its bridge-binary test and loses only the overlay test | Those files contain non-overlay tests, and coverage must not drop. |
| `bridge_binary` fixture | `tests/system_tools/conftest.py` | All users of the fixture move to `system_tools/`. |
| Codereview renames | Single-domain files lose `issueNNN_` / timestamp naming. Colliding `test_category*` files get descriptive names from their docstrings | Names describe the subsystem. Provenance stays in docstrings and `git log --follow`. |
| Catch-all files | Moved whole, as-is (`test_batch*`, `test_issue*`, `test_p0/p1_*`, `test_post_2_3_9_*`) | Splitting them is Phase 3. The hygiene guard freezes them in an allowlist, so no new ones can be added and the list can only shrink. |
| `tests/ui/test_search_dlg.py` | Becomes `tests/search/test_search_dialog_widget.py` | Collides with the root `test_search_dlg.py`. The merge is Phase 3. |
| Markers | `--strict-markers` plus the 8 markers from the design | Typos in marker names now fail fast. |
| Qt-heavy autouse cleanup | No code change. The widget/event-loop teardown in `_cleanup_main_windows` already runs only when `QApplication.instance()` exists | What runs unconditionally is either cheap (empty tracking lists, resetting singletons) or needed for isolation (draining `QThreadPool` works without an app). Gating it further would add risk for no measurable gain, because `pytest-qt`'s session `qapp` is alive after the first UI test. |
| Marker application | `conftest.py` auto-applies `ui` (tests using `qtbot`/`qapp`) and `packaging`/`i18n` (by domain) | Makes `-m "not ui and not slow"` a real fast subset from day one. |
| `scripts/ATBCmder_test.sh` | Config goes to `mktemp -d`, removed on exit | Keeps runtime state out of `tests/`. |

## Task List

- [ ] Task 1: Capture baseline (collected count + failure set) on the current tree
- [ ] Task 2: Add `tests/_paths.py` and replace all `__file__`-based repo path lookups
- [ ] Task 3: Extract shared network-transfer fakes into `tests/vfs/_helpers.py`
- [ ] Task 4: Move the 5 Go tests into `src/atbsys-bridge/`, delete the overlay wrappers, promote `bridge_binary`
- [ ] Task 5: Move all Python files into the 13 domain packages (git mv), delete `tests/codereview/` and `tests/ui/`
- [ ] Task 6: Fold `test_tree_model_scratch.py` into `test_tree_model.py`
- [ ] Task 7: Register pytest markers with `--strict-markers`, add `pytest-cov`, and gate Qt-heavy autouse cleanup
- [ ] Task 8: Make `scripts/ATBCmder_test.sh` write its config to `mktemp -d`
- [ ] Task 9: Add the `tests/packaging/test_test_suite_hygiene.py` guard
- [ ] Task 10: Add `tests/README.md` and update `AGENTS.md`
- [ ] Task 11: Verify that the collected count and failure set match the baseline, then run ruff and go vet

## Edge Cases

- **Tests that read sibling files via `__file__`** (`test_demo_*` use `dirname(__file__)` only as a
  scratch directory, `test_directory_loader_vfs` writes to `Path(__file__).parent / "tmp"`): these
  are converted to `TESTS_ROOT`, so they behave as before after the move.
- **Tests that inspect the test tree itself** (hygiene and CI-lint tests): re-checked after the move.
- **Untracked `tests/tmp/` scripts and the empty `src/atbcmder/tests/`**: deleted.
  `tests/.gitignore` keeps ignoring `tmp/`.
