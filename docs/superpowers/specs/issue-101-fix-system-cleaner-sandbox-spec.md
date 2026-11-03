# Specification: Issue #101 - Fix System Cleaner Unknown Size & Wildcard Traversal in App Sandbox

## 1. Overview & Context

- **Issue**: #101 ([sandbox-system-tools] 修复系统垃圾清理 (System Cleaner) 在 App Store 沙盒下所有目录显示 Unknown 与 Edge 路径遍历问题)
- **Component**: `src/atbsys-bridge/cmd/clean/` (Go engine) & `src/atbcmder/core/atbsys/bridge.py` (Python bridge)
- **Parent Epic**: #100 (sandbox-system-tools)

## 2. Problem Statement & Root Cause Analysis

### 2.1 SUID Binary Prohibition in App Sandbox
The Go-based `atbsys` helper tool identifies running applications in `ownerState()` (`src/atbsys-bridge/cmd/clean/app_scan.go`) by executing `/bin/ps -ww -axo pid=,args=`. In macOS App Sandbox environments, executing binaries with the setuid bit (`/bin/ps`) triggers kernel-level denial:
```
deny(1) forbidden-exec-sugid
```
When `ps` execution fails:
1. `ownerState()` receives an error from `env.captureProcesses(ctx)` and falls back to returning `"unknown"`.
2. In `scanCleanableWithProbe()`, `check()` fails with `fmt.Errorf("app_%s", state)`.
3. Candidate items receive `ReasonCode: "app_unknown"`.
4. File sizing and snapshotting logic is bypassed; `item.SizeKnown` remains `false` and `item.SizeBytes` remains `0`.
5. The UI shows "Unknown" for all application cache sizes and "Application state is unknown", with total reclaimable space as 0 B.

### 2.2 Unreadable Parent Directory in Wildcard Rule Expansion
In `src/atbsys-bridge/cmd/clean/app_rules.go`, browser cache rules contain wildcard patterns (e.g. `Library/Application Support/Microsoft Edge/*/Cache`). During expansion in `applicationCandidates()`, the engine attempts `os.ReadDir(base)` on intermediate directory `~/Library/Application Support/Microsoft Edge`. Under App Sandbox privacy protection (`com.apple.macl`), reading this directory fails.
The current code erroneously treats the unreadable parent directory as an "unavailable" cleanup item:
```go
entries, err := os.ReadDir(base)
if err != nil {
    result = append(result, ruleCandidate{base, rule, "unavailable"})
    return
}
```
This causes:
1. The parent directory `Microsoft Edge` is listed as a cleanup candidate with reason `unavailable` ("Cannot access this item").
2. Global scan status is flagged as `partial`, displaying "Scan incomplete" at the bottom of the panel.

## 3. Architecture & Solution Design

### 3.1 Transmit Running Applications from Python via NSWorkspace
macOS AppKit provides `NSWorkspace.sharedWorkspace().runningApplications()`, which is fully compliant with App Sandbox restrictions and incurs zero SUID or process-spawning penalties.

1. **Python Bridge Implementation (`src/atbcmder/core/atbsys/bridge.py`)**:
   - Introduce `_get_running_apps_token_string() -> str`:
     - Checks `os.environ.get("ATBSYS_RUNNING_APPS")` first to support tests.
     - Calls `NSWorkspace.sharedWorkspace().runningApplications()` to collect `bundleIdentifier()`, `localizedName()`, and bundle directory names.
     - Formats tokens as a comma-delimited string (e.g. `"com.apple.dt.Xcode,Xcode,com.tencent.xinWeChat,WeChat"`).
   - In `_configure_plan_storage()`, insert `ATBSYS_RUNNING_APPS` into the child process environment for `run_clean_scan()` and `run_clean_execute()`.

### 3.2 Sandbox-Aware Running App Detection in Go Engine (`atbsys`)
1. **Sandbox Detection**:
   ```go
   func isSandboxed() bool {
       return os.Getenv("APP_SANDBOX_CONTAINER_ID") != "" || strings.Contains(os.Getenv("HOME"), "/Library/Containers/")
   }
   ```
2. **Running App Tracker**:
   - Parse `ATBSYS_RUNNING_APPS` into token sets and bundle ID lists.
   - If `ATBSYS_RUNNING_APPS` is set or sandbox is detected:
     - Bypass `/bin/ps` invocation entirely in `newCleanupEnvironment()`.
     - In `ownerState(ctx, app)`:
       - Match `app.ID` (exact and prefix `app.ID + "."`), `app.Bundles`, and `app.Name` against the running tracker.
       - If matched, return `"running"`.
       - If not matched, return `"idle"`.
   - In `runProcessListing()`, add an explicit guard against calling `/bin/ps` when `isSandboxed()` is true.

### 3.3 Silent Skip for Unreadable Intermediate Directories in Wildcards
In `src/atbsys-bridge/cmd/clean/app_rules.go`:
1. In `applicationCandidates()`:
   - When expanding wildcards (`strings.ContainsAny(component, "*?[")`), if `os.ReadDir(base)` fails:
     - Silently return without appending an `unavailable` candidate.
   - For intermediate directory checks (`index < len(parts)`):
     - If `os.Lstat(base)` fails or directory is unreadable, silently return.
     - Only candidate leaf targets (`index == len(parts)`) report status.

## 4. Acceptance Criteria & Test Coverage

- [x] Python bridge extracts running applications from `NSWorkspace` and injects `ATBSYS_RUNNING_APPS`.
- [x] Go engine parses `ATBSYS_RUNNING_APPS`, recognizes sandbox environment, and bypasses `/bin/ps`.
- [x] In sandbox mode, cache items for idle applications calculate accurate sizes, `item.SizeKnown = true`, and total reclaimable space is correctly computed.
- [x] Wildcard expansion on unreadable parent directories silently skips without adding unavailable items or triggering `ScanStatus: partial`.
- [x] All PySide6 tests in `tests/test_clean_panel.py` pass.
- [x] All Go unit tests in `src/atbsys-bridge/cmd/clean/` pass.
- [x] Multi-language catalog integrity preserved across 31 languages.
