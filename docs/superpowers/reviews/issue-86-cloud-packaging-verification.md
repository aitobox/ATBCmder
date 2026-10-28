# Issue #86 verification

## Implemented behavior

All four existing Nuitka commands now explicitly include Dropbox, Stone, Google client/auth packages and Google discovery data. They no longer exclude Stone. Each runs `check_cloud_dependencies.py --install` with the exact interpreter used for compilation; unsuccessful installation or fresh-process verification aborts the build.

Dropbox's missing-SDK error now tells installed-app users to update or reinstall ATBCmder. The new message is translated in all 31 existing PO/MO catalogs and the curated glossary. Comparing compiled catalogs with `origin/main` found zero removed entries and zero altered existing translations.

## Automated verification

- New regressions were observed failing before implementation and passing afterward.
- Fresh final targeted suite: **85 passed** (Dropbox, Google Drive, packaging and i18n).
- Four Bash syntax checks and `git diff --check`: passed.
- String extraction: 3381 unique messages, no warnings.
- Actual release environment `.atb_env`: reproduced missing Dropbox, Stone and Google SDK modules; `--install` repaired them, fresh verification passed and Dropbox VFS reported SDK availability.
- Independent whole-branch review: no actionable Critical, Important or Minor findings.

Full suite command:

```bash
PYTHONPATH=src:. QT_QPA_PLATFORM=offscreen conda run -n ATBCmder python -m pytest tests/ -q --tb=short
```

Result: **3158 passed, 3 skipped, 2 failed** in 782.98 seconds. The two failures are existing offscreen widget visibility assertions:

- `tests/test_options_system_status_capsule.py::test_main_window_set_status_widget_visible`
- `tests/test_paywall_dialog.py::test_main_window_toolbar_badge_position_and_click`

Both failed identically when rerun on an untouched temporary archive of `origin/main` (`ef387d7f`) and on the final feature branch. No UI code involved in those assertions is changed by this PR. The full suite is not green; these failures are recorded as baseline issues, not silently excluded.

## Compiled artifact verification

Nuitka 4.1.3 built a standalone ARM64 macOS `.app` from an offline smoke entry using the same six explicit cloud package includes and Google package-data option. It compiled 486 C files, linked 487 inputs and bundled 605 Google discovery data files plus the certifi certificate bundle.

The compiled executable was run from `/tmp`, with `PYTHONPATH`, `PYTHONHOME`, `PYTHONSTARTUP` and `PYTHONUSERBASE` unset. It passed:

- Dropbox/Stone imports and `WriteMode` runtime type operations.
- Dropbox SDK client construction and close with a fake offline token.
- Google client/auth imports and local `drive.v3` discovery lookup.
- Static Drive service/request construction and close without sending a request.

This verifies the focused standalone cloud SDK bundle. A signed production ATBCmder installation and a real authorized Dropbox account connection were not exercised. Google Drive runtime discovery fallback remains scoped to #87.

## Scope and delivery

The pre-existing unpushed local UI commit `1f86d3ab` was excluded from this feature branch. Preserve it when synchronizing local `main`. PR delivery and merge status are recorded in the issue work log and automation state.

## CI synchronization remediation

The first PR run on x86 completed with **3153 passed, 9 skipped, 1 failed**. All 14 new cloud regressions passed. The sole failure, `test_flat_model_streams_batches`, also failed in the existing `main` run for `ef387d7f`.

That test treated a stopped QThread and the absence of excluded entries as proof that queued results had reached the model. Empty intermediate entries satisfy that predicate. It now waits for the public `model.is_loading` contract after both initial navigation and flat-view refresh, and shuts down the model in `finally`. The original nested-entry and exclusion assertions are unchanged; production file-model code is untouched.

After this test-only remediation, **74 related filesystem/cloud/build/catalog tests passed**, and the previously failing test passed in **10 fresh pytest processes**. Independent review confirmed that synchronization improved without weakening either assertion. A new remote CI run is required before merge.
