# Implementation Plan: Issue #101 - Fix System Cleaner Unknown Size & Wildcard Traversal in App Sandbox

## Task 1: Go Engine Unit Tests (TDD)
- **Files**: `src/atbsys-bridge/cmd/clean/clean_test.go`
- **Tests**:
  1. `TestOwnerStateWithRunningAppsEnv`: Verify that `ATBSYS_RUNNING_APPS` detects running applications (exact bundle ID, helper prefix, bundle names) without calling `/bin/ps`.
  2. `TestOwnerStateSandboxNoSUID`: Verify that in sandbox mode (`APP_SANDBOX_CONTAINER_ID`), `/bin/ps` is never invoked, idle apps are identified as `idle`, and size calculation succeeds with `SizeKnown = true`.
  3. `TestApplicationCandidatesUnreadableParentWildcard`: Verify that when an intermediate directory in a wildcard pattern (e.g. `Microsoft Edge`) is unreadable, `applicationCandidates` silently skips it without returning an `unavailable` candidate or causing `partial` scan status.

## Task 2: Implement Go Engine Changes & Build atbsys
- **Files**:
  - `src/atbsys-bridge/cmd/clean/app_scan.go`
  - `src/atbsys-bridge/cmd/clean/app_rules.go`
- **Implementation**:
  1. Add `isSandboxed() bool` and `runningAppsTracker`.
  2. Wire `runningAppsTracker` in `newCleanupEnvironment` and update `ownerState` to use it when present or sandboxed.
  3. Guard `runProcessListing` against running `/bin/ps` in sandbox.
  4. In `app_rules.go` `applicationCandidates`, silently return on `os.ReadDir` errors during wildcard expansion and unreadable intermediate directories.
  5. Run `go test ./...` in `src/atbsys-bridge/`.
  6. Execute `bash scripts/build_atbsys.sh` to produce updated universal/arm64 binaries.

## Task 3: Implement Python Bridge & Tests
- **Files**:
  - `src/atbcmder/core/atbsys/bridge.py`
  - `tests/test_clean_panel.py`
- **Implementation**:
  1. Implement `_get_running_apps_token_string()` leveraging `AppKit.NSWorkspace.sharedWorkspace().runningApplications()`.
  2. Update `_configure_plan_storage()` to insert `ATBSYS_RUNNING_APPS` into `QProcessEnvironment`.
  3. Add tests in `tests/test_clean_panel.py` verifying running app token generation, sandbox environment propagation, and `size_known: true` rendering in UI.
  4. Run `pytest tests/test_clean_panel.py`.

## Task 4: Complete Verification & Code Review Transition
- **Steps**:
  1. Compile all .mo files via `PYTHONPATH=. python scripts/compile_mo.py`.
  2. Run full pytest suite across repository.
  3. Verify git diff is clean, structured, and focused.
  4. Transition state machine to `reviewing`.
