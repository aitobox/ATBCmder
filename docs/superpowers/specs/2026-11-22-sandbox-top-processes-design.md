# Design: Mac App Store Sandbox Top Processes Monitoring & Running Applications Fix

**Date:** 2026-11-22  
**Status:** Proposed (Awaiting Approval)  
**Affected Components:** `src/atbsys-bridge/cmd/status/`, `src/atbcmder/ui/system_tools/status_popup.py`, `src/atbcmder/ui/system_tools/system_status_panel.py`, i18n catalogs, Go & pytest suites

---

## 1. Problem Statement & Empirical Root Causes

In Mac App Store (`com.apple.security.app-sandbox = true`) builds such as `/Applications/ATBCmder.app` (v2.8.0 build 1564), users cannot monitor which applications or developer/CLI processes consume CPU and memory—neither in the **System Overview** popover (`StatusPopup`) nor in the full **System Monitor** dialog (`SystemStatusPanel`):

1. **Empty `top_processes` in `atbsys` under App Sandbox**:
   - `src/atbsys-bridge/cmd/status/metrics.go` (`collector.processes`) gathers process metrics by executing `/bin/ps -arcwwwxo pid,%cpu,rss,comm`.
   - `/bin/ps` is a setuid-root binary (`-rwsr-xr-x`), which the macOS App Sandbox kernel policy blocks with `EPERM` (`Operation not permitted`). As a result, `StatusSnapshot.top_processes` is always `[]` in App Store builds, leaving the `Top Processes` table in `StatusPopup` (`src/atbcmder/ui/system_tools/status_popup.py`) completely empty.
2. **System Monitor (`SystemStatusPanel`) replaced `Top Processes` with `Running Applications` (issue #102), which also appears blank in `/Applications/ATBCmder.app`**:
   - Inspection and profiling of `RunningAppsWorker._fetch_apps()` (`src/atbcmder/ui/system_tools/system_status_panel.py`) revealed why users see an empty table in `/Applications/ATBCmder.app`:
     - On every 3-second poll, `_fetch_apps()` iterates all ~141 `NSWorkspace.sharedWorkspace().runningApplications()` entries (including `Prohibited` Widget/XPC/extension noise) and calls `ns_image.TIFFRepresentation()` synchronously with zero caching (`setSize_(NSSize(24, 24))` does not prevent AppKit from rasterizing multi-resolution 1024×1024 `.icns` icons into multi-megabyte uncompressed TIFF buffers).
     - Measured wall-clock duration on this machine for one poll cycle: **30.80 seconds** before `apps_updated` is emitted even once (opening the dialog for <30 seconds leaves `apps_table` completely blank).
     - In addition, `_fetch_apps()` calls AppKit `NSImage.TIFFRepresentation()` without an `NSAutoreleasePool` and constructs `QPixmap.fromImage()` inside a background `QThread` (violating Qt's GUI-thread-only rule for `QPixmap`), and `_populate_running_apps_table()` allocates ~141 `QLabel` cell widgets via `setCellWidget(row, 0, icon_label)` on every refresh.
     - By contrast, reading only `NSWorkspace` metadata (filtered to `Regular` + `Accessory` policies) inside an `objc.autorelease_pool()` and resolving cached `QIcon`s on the main GUI thread via `QFileIconProvider` ran in **0.016s–0.020s** (>1500× faster) under equivalent sandbox restrictions.

### Kernel Sandbox Policy & Mac App Store Compliance Verification

Empirical verification on macOS 27.2.1 (Darwin) and against the shipped `/Applications/ATBCmder.app` bundle establishes that current-user process monitoring is both kernel-permitted and ITMS-compatible:

1. **Seatbelt policy inspection (`/System/Library/Sandbox/Profiles/`)**:
   - `system.sb:191`: `(allow sysctl-read)` permits `sysctl(CTL_KERN, KERN_PROC, KERN_PROC_UID, getuid())`.
   - `appsandbox-common.sb:382-392`: `appsandbox-process-common` defines `(deny process-info*)`, `(allow process-info-pidinfo)` (unscoped, not restricted to `(target self)`), and `(allow process-info-rusage (target self))`.
2. **Live Seatbelt test under equivalent `appsandbox-process-common` rules**:
   - `/bin/ps` → `EPERM` (`Operation not permitted`).
   - `proc_listallpids()` → `EPERM` (`Operation not permitted`).
   - `proc_pid_rusage()` on non-self PIDs → `EPERM`.
   - `sysctl({CTL_KERN, KERN_PROC, KERN_PROC_UID, getuid()})` + `proc_pidinfo(pid, PROC_PIDTASKALLINFO, ...)` + `proc_pidpath(pid, ...)` → **496 / 496** current-user processes succeeded (`0` failures, `0` root/other-UID PIDs probed, `0` sandbox violation logs), accurately covering apps, Electron/browser renderers, Python/Node/Go CLI processes, language servers, and VMs.
   - Note: `kinfo_proc.kp_proc.p_pctcpu` is `0` on Darwin; real-time CPU % must be computed from cumulative `pti_total_user + pti_total_system` Mach absolute time deltas converted via `mach_timebase_info`.
3. **ITMS / Mac App Store binary symbol check**:
   - Inspecting the already App-Store-approved `/Applications/ATBCmder.app/Contents/MacOS/psutil/_psutil_osx.so` confirms it already links `_proc_pidfdinfo`, `_proc_pidinfo`, `_proc_pidpath`, `_sysctl`, and `_sysctlbyname`. No private symbols or `dlsym` workarounds are needed.

---

## 2. Intent, Goals, Non-Goals, Anti-Goals & Constraints

### Intent
Give Mac App Store users **zero-configuration, out-of-the-box visibility** in both **System Overview** and **System Monitor** into which daily applications and developer/CLI processes are consuming CPU and memory, while keeping all existing non-sandbox capabilities intact and fixing the blank/laggy `Running Applications` view.

### Goals
1. **Native Darwin CGO Process Collector (`atbsys`)**: Enumerate and measure current-user (`getuid()`) processes in `atbsys` using `sysctl(KERN_PROC_UID)` + `proc_pidinfo(PROC_PIDTASKALLINFO)` + `proc_pidpath()`, returning top processes ranked by both CPU % and RSS memory so memory-heavy idle dev processes are also visible.
2. **Live `Top Processes` in `StatusPopup` ("System Overview")**: Populate the existing Top 5 process table in both sandbox and non-sandbox builds, adding a subtle scope indicator (`"Current user processes"`) when sandboxed.
3. **Dual-Tab Bottom Section in `SystemStatusPanel` ("System Monitor") when Sandboxed**:
   - Present a `QTabWidget` with **`Top Processes`** (default tab, showing CPU% and Memory MB for all current-user processes including CLI/dev/helper processes) and **`Running Applications`** (second tab, fixed for instant loading and filtering out `Prohibited` Widget/XPC background noise by default).
   - Provide smart, App-Store-compliant right-click actions in `Top Processes` under sandbox (GUI app controls via `NSRunningApplication` when PID matches a running GUI app, plus `View in Activity Monitor…`, with zero `SIGTERM`/`SIGKILL` or `os.kill()`).
4. **Preserve Non-Sandbox Behavior**: Direct/DMG builds continue to prefer `/bin/ps` (retaining visibility into root/system processes like `WindowServer` and `mds_stores`, plus `SIGTERM`/`SIGKILL` management in `SystemStatusPanel`), falling back to native collection only if `/bin/ps` fails.

### Non-Goals
- Monitoring `root` or other-UID processes (e.g., `WindowServer`, `kernel_task`, `mds_stores`) inside the App Sandbox.
- Reproducing Activity Monitor's `phys_footprint` via `proc_pid_rusage` on other PIDs (blocked by `(allow process-info-rusage (target self))`; RSS in MB matches the existing `/bin/ps -o rss` metric).
- Introducing an external unsandboxed Helper installer or `NSUserUnixTask` script setup.
- Exposing a toggle in `Running Applications` to display `Prohibited` background extensions (filtering to `Regular` + `Accessory` is unconditional per user choice).

### Anti-Goals
- Do **not** expose `Terminate Process (SIGTERM)`, `Force Kill Process (SIGKILL)`, or call `os.kill()` in App Sandbox mode (Apple Guideline 2.4.5(v) compliance).
- Do **not** call `proc_listallpids()` or probe `root`/other-UID PIDs inside the sandbox (`KERN_PROC_UID` strictly scopes queries to `getuid()`).
- Do **not** add new entitlements or weaken `scripts/entitlements.mas.plist` / `scripts/entitlements.helper.plist`.
- Do **not** use `dlsym` obfuscation or undocumented private frameworks.
- Do **not** call `NSImage.TIFFRepresentation()` or construct `QPixmap` on a background `QThread`.
- Do **not** break hermetic Go audit tests (`TestAuditSnapshotReturnsPartialAndCachesStaticProbes`, `TestAuditFailedMetricsExposeAvailability`) that pass a mock `probeRunner`.

### Constraints
- Must build cleanly as a Universal Binary (`arm64` + `x86_64`, `CGO_ENABLED=1`, `MACOSX_DEPLOYMENT_TARGET=12.0`) via `scripts/build_atbsys_bridge.py`.
- Backward-compatible `StatusSnapshot` / `ProcessInfo` JSON wire format (`pid`, `name`, `cpu_pct`, `mem_mb`).
- Must respect `frameTimeout` (750 ms) and `ctx.Done()` cancellation in `atbsys`.
- 100% of new/updated UI text wrapped in `tr()`, updated in `retranslate_ui()`, and synced across all 31 locale catalogs via `scripts.sync_catalogs`.

---

## 3. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Approach A (Selected)** | Native CGO `KERN_PROC_UID` + `proc_pidinfo` collector in `atbsys` (top CPU + top RAM merged); enable `Top Processes` in `StatusPopup`; use `QTabWidget` (`Top Processes` default + `Running Applications` fixed & filtered to `Regular`+`Accessory`) in sandboxed `SystemStatusPanel`. | Zero user setup, 100% MAS-compliant, shows dev/CLI processes with CPU% and RSS in both views, preserves and fixes `Running Applications`. Adds one tab bar in sandboxed `SystemStatusPanel`; misses `root` PIDs (`WindowServer`). | **Adopted** |
| **Approach B** | Same native collector + `StatusPopup`, but remove `Running Applications` completely and show only a single `Top Processes` card in `SystemStatusPanel`. | Minimal UI divergence between MAS and DMG builds, but throws away issue #102's app icon/bundle ID/status view. | Rejected |
| **Approach C** | Native collector only for `StatusPopup`, while keeping `Running Applications` alone in `SystemStatusPanel` with added CPU/RAM columns. | Clicking `Open Full System Monitor →` from `StatusPopup` would hide the very CLI/helper processes (`python`, `node`, `Chrome Helper`) just seen in the popover. | Rejected |
| **External Helper / `NSUserUnixTask`** | Separate DMG-style privileged helper binary or user-installed script in `~/Library/Application Scripts/`. | Can read `root` processes / `ps`, but violates the zero-configuration, out-of-the-box requirement for MAS users. | Rejected |

---

## 4. Architecture & Component Design

### 4.1 Go Telemetry Engine (`src/atbsys-bridge/cmd/status/`)

#### New Files
- `src/atbsys-bridge/cmd/status/processes_darwin.go` (`//go:build darwin && cgo`)
- `src/atbsys-bridge/cmd/status/processes_other.go` (`//go:build !darwin || !cgo`)

#### Darwin Native Collector (`processes_darwin.go`)
Uses CGO with `<sys/sysctl.h>`, `<libproc.h>`, `<mach/mach_time.h>`, and `<unistd.h>` (using C struct fields directly rather than hardcoded byte offsets for `arm64`/`x86_64` ABI safety):

1. **Scoped PID Enumeration**:
   - Call `sysctl` with MIB `{CTL_KERN, KERN_PROC, KERN_PROC_UID, int(getuid())}` (first call with `NULL` buffer to size, allocate with slight headroom, retry up to 3 times on `ENOMEM`).
   - Extract `kp_proc.p_pid` (`> 0`) from each `struct kinfo_proc`; ignore non-positive PIDs.
2. **Per-Process Metrics (`PROC_PIDTASKALLINFO`)**:
   - For each enumerated PID, call `proc_pidinfo(pid, PROC_PIDTASKALLINFO, 0, &info, sizeof(info))`. Skip PIDs that exited mid-scan (`ret <= 0`).
   - Record identity key `(pid, pbi_start_tvsec, pbi_start_tvusec)` to prevent CPU% spikes on PID reuse.
   - Extract `pti_resident_size` (bytes), `pti_total_user + pti_total_system` (Mach absolute ticks), and fallback name (`pbi_name` if non-empty, else `pbi_comm`).
3. **CPU % Calculation**:
   - Convert cumulative ticks to nanoseconds via `mach_timebase_info` (`numer / denom`, cached once via `sync.Once`).
   - Store previous sample map per `collector` (`processTracker` with `sync.Mutex`, `samples map[int]processSample`, `lastAt time.Time`) — **not** package-global state, so concurrent or repeated Go tests remain isolated.
   - **First-sample behavior** (mirroring `cpu_darwin.go`): if `lastAt.IsZero()`, perform baseline sample 1, wait 100 ms using a context-cancellable `select` (`<-ctx.Done()` vs `<-time.After(100 * time.Millisecond)`), then take sample 2 so single-shot invocations (`atbsys status --once --json`) produce live CPU percentages instead of all `0.0%`.
   - For subsequent frames, compute wall-clock `dt = now.Sub(lastAt)` (require `dt >= 50ms`; if smaller, return cached/zero CPU without resetting baseline).
   - For each PID present in the previous map with matching `(pbi_start_tvsec, pbi_start_tvusec)` and `ticks2 >= ticks1`:
     $$\text{CPUPct} = \frac{(ticks_2 - ticks_1) \times \text{tickToNs}}{dt_{ns}} \times 100.0$$
     Clamped to `[0, float64(runtime.NumCPU()) * 100.0]` and rounded to 1 decimal place (matching `/bin/ps` multi-core CPU% convention, e.g. `150.0%` for 1.5 cores).
   - Prune exited PIDs from `tracker.samples` on each completed sample so memory stays bounded.
4. **Full Process Name Resolution**:
   - Do **not** call `proc_pidpath()` on all ~500 processes on every tick. Only after `selectTopProcesses()` chooses the final 15–30 winners, call `proc_pidpath(pid, pathBuf, PROC_PIDPATHINFO_MAXSIZE)` for each winner. If `ret > 0`, use `filepath.Base(path)` (avoids 16-byte `p_comm` truncation and mid-UTF-8 byte slicing on CJK app names); otherwise fall back to `pbi_name` or `pbi_comm`.
5. **Dual-Criterion Top Selection (`selectTopProcesses` in `metrics.go`)**:
   - `selectTopProcesses(all []ProcessInfo, cpuLimit, memLimit int) []ProcessInfo` (called with `cpuLimit = 15, memLimit = 15`):
     - Collect top `cpuLimit` entries sorted by `(CPUPct desc, MemMB desc, PID asc)`.
     - Collect top `memLimit` entries sorted by `(MemMB desc, CPUPct desc, PID asc)`.
     - Union and deduplicate by `PID` (up to 30 processes), then sort the combined slice by `(CPUPct desc, MemMB desc, PID asc)`.
     - Applied uniformly to both `/bin/ps` and native Darwin paths so memory-heavy idle processes (e.g., `VirtualMachine`, language servers, browsers) always surface.
   - Return `(selected, sumCPU, true)` where `sumCPU` aggregates CPU% across all scanned processes before top-N filtering.

#### Routing & Test Hermeticity (`metrics.go`, `probe.go`)
- Add optional field `nativeProcesses func(context.Context) ([]ProcessInfo, float64, bool)` on `collector`:
  - In `newCollector(run probeRunner)`: when `run == nil` (production `defaultCollector`), set `nativeProcesses = c.collectNativeProcesses`; when a custom mock `run` is passed, leave `nativeProcesses = nil` (unless tests assign it explicitly). This keeps `TestAuditSnapshotReturnsPartialAndCachesStaticProbes` and `TestAuditFailedMetricsExposeAvailability` 100% deterministic.
- `isSandboxedProcessEnv()` helper: returns `runtime.GOOS == "darwin" && (os.Getenv("APP_SANDBOX_CONTAINER_ID") != "" || strings.Contains(os.Getenv("HOME"), "/Library/Containers/"))`.
- In `collector.processes(ctx)`:
  1. If `isSandboxedProcessEnv()` and `c.nativeProcesses != nil`: return `c.nativeProcesses(ctx)` directly (never attempting to spawn `/bin/ps`).
  2. Otherwise, attempt `/bin/ps -arcwwwxo pid,%cpu,rss,comm` via `c.probe(ctx, ...)` and pass parsed rows through `selectTopProcesses(all, 15, 15)`.
  3. If `/bin/ps` fails or returns invalid data and `c.nativeProcesses != nil`, fall back to `c.nativeProcesses(ctx)`.
- In `processes_other.go` (`!darwin || !cgo`): `func (c *collector) collectNativeProcesses(context.Context) ([]ProcessInfo, float64, bool) { return nil, 0, false }`.

---

### 4.2 Floating Popover (`src/atbcmder/ui/system_tools/status_popup.py`)

- Import `is_sandboxed` from `atbcmder.platform.macos_sandbox`.
- Replace the single `self.proc_title_label` addition in `_build_ui()` with a horizontal header row (`QHBoxLayout`):
  - Left: `self.proc_title_label = QLabel(tr("Top Processes"))` (bold, unchanged).
  - Stretch.
  - Right: `self.proc_scope_label = QLabel(tr("Current user processes"))` (muted styling `"color: gray; font-size: 11px;"`), `setVisible(is_sandboxed())`.
- Keep `_update_processes(snap.top_processes)` showing top 5 entries in-place (`proc_table` columns: `PID`, `Name`, `CPU %`, `RAM`).
- Update `retranslate_ui()` to also refresh `self.proc_scope_label.setText(tr("Current user processes"))`.

---

### 4.3 Full System Monitor (`src/atbcmder/ui/system_tools/system_status_panel.py`)

#### Layout & Dual-Tab Bottom Section
- Unify window dimensions for both sandbox and non-sandbox modes to `resize(1020, 780)` and `setMinimumSize(880, 640)` so the bottom tabbed monitor has full vertical room.
- In `_build_ui()`:
  - **When `is_sandboxed()` is `True`**:
    - Create `self.bottom_tabs = QTabWidget()` (`objectName = "statusBottomTabs"`).
    - Tab 0 (default): `self.proc_section = self._create_processes_card()`, label `tr("Top Processes")`.
    - Tab 1: `self.apps_section = self._create_running_apps_card()`, label `tr("Running Applications")`.
    - `main_layout.addWidget(self.bottom_tabs, 1)`.
  - **When `is_sandboxed()` is `False`**:
    - Unchanged: `self.proc_section = self._create_processes_card()`, `main_layout.addWidget(self.proc_section, 1)` (no `bottom_tabs`, no `apps_section`, no `RunningAppsWorker`).
  - Keeping `self.proc_section` and `self.apps_section` as `QGroupBox` instances (optionally `setFlat(True)` inside tabs — *author call: left to builder's visual polish, keeping `.title()` non-empty for accessibility and existing tests*) preserves all widget attributes and `retranslate_ui()` contracts.

#### `Top Processes` Card & Sandbox-Safe Context Menu
- In `_create_processes_card()`: add `self.proc_scope_label = QLabel(tr("Current user processes (App Sandbox)"))` (muted `"color: gray; font-size: 11px;"`) at the right end of `search_layout`, visible only when `is_sandboxed()`.
- In `_update_processes(procs)`: **remove** `if is_sandboxed(): return`; guard instead with `if not hasattr(self, "proc_table"): return`.
  - Keep existing selection, search filter, and sort preservation logic (`NumericTableWidgetItem` for PID, CPU %, Memory MB).
- Maintain `self._running_apps_by_pid: dict[int, RunningAppInfo] = {}` on `SystemStatusPanel`, refreshed whenever `slot_apps_updated(apps)` arrives.
- Update `_create_process_context_menu(pid: int, name: str)`:
  - **When `is_sandboxed()` is `True`**:
    - Look up `app_info = self._running_apps_by_pid.get(pid)`.
    - If `app_info` is present (the PID belongs to a GUI/accessory application):
      - `Quit %1` → `self._quit_app(app_info, force=False)` (`NSRunningApplication.terminate()`)
      - `Force Quit %1` → `self._quit_app(app_info, force=True)` (`NSRunningApplication.forceTerminate()`)
      - Separator
      - `Bring to Front` → `self._bring_app_to_front(app_info)` (`activateWithOptions_(0)`)
      - `Reveal in Finder` → `self._reveal_app_in_finder(app_info)` (`open -R <bundle_path>`, disabled if `not app_info.bundle_path`)
      - Separator
      - `View in Activity Monitor…` → `self._open_activity_monitor()`
    - Otherwise (CLI/dev/helper process, or before first worker update):
      - `View in Activity Monitor…` → `self._open_activity_monitor()`
    - **Never** add `Terminate Process (SIGTERM)` or `Force Kill Process (SIGKILL)`, and never call `os.kill()`.
  - **When `is_sandboxed()` is `False`**:
    - Unchanged (`Terminate Process (SIGTERM)` and `Force Kill Process (SIGKILL)`).

#### `Running Applications` Fix (Performance, Thread Safety & Filtering)
1. **Filter out `Prohibited` background noise (`RunningAppsWorker._fetch_apps`)**:
   - Wrap body in `with objc.autorelease_pool():` (graceful fallback if `objc` unavailable, though PyObjC includes both `objc` and `AppKit`).
   - Only include entries whose `app.activationPolicy()` is `NSApplicationActivationPolicyRegular` or `NSApplicationActivationPolicyAccessory` (excluding `NSApplicationActivationPolicyProhibited`, which filters out ~56 macOS Widget/XPC extensions while keeping normal Dock apps and menu-bar utilities).
   - Remove `_extract_icon_pixmap()` / `NSImage.TIFFRepresentation()` / `QImage` / `QPixmap` completely from `RunningAppsWorker`. Leave `RunningAppInfo.icon_pixmap = None` in worker output (keeping the field on `RunningAppInfo` for unit-test backward compatibility) and populate `bundle_path`.
   - Log exceptions inside `RunningAppsWorker.run()` / `_fetch_apps()` with `logger.warning(...)` instead of `logger.debug(...)` so failures are visible in user logs.
2. **Main-thread icon resolution & caching (`SystemStatusPanel`)**:
   - Initialize `self._icon_provider = QFileIconProvider()` and `self._app_icon_cache: dict[str, QIcon] = {}` (bounded to 512 entries; clear/evict oldest if exceeded) when `apps_table` is created.
   - Helper `_resolve_app_icon(app_info: RunningAppInfo) -> QIcon`:
     1. If `app_info.icon_pixmap is not None` (unit test fixture), return `QIcon(app_info.icon_pixmap)`.
     2. If `app_info.bundle_path`: check `self._app_icon_cache`; on miss, fetch `self._icon_provider.icon(QFileInfo(app_info.bundle_path))`, cache if non-null, else cache/return `SP_FileIcon`.
     3. Otherwise return `self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)`.
   - Set `self.apps_table.setIconSize(QSize(20, 20))` and render column 0 using a reused non-editable `QTableWidgetItem` (`icon_item.setIcon(icon)`), removing `QLabel` + `setCellWidget(row, 0, ...)` completely.
3. **Table & `retranslate_ui()` updates**:
   - In `slot_apps_updated(apps)`: update `self._running_apps_by_pid = {a.pid: a for a in apps if a.pid > 0}`, then call `_populate_running_apps_table(apps)`.
   - In `retranslate_ui()`: update `self.proc_scope_label`, `self.bottom_tabs.setTabText(0, tr("Top Processes"))`, `self.bottom_tabs.setTabText(1, tr("Running Applications"))`, `self.proc_section`, and `self.apps_section`.

---

## 5. Internationalization (i18n)

All UI strings use `tr()`, with `retranslate_ui()` updating every visible label and tab title:
- **New `msgid`s** (must be translated idiomatically across all 31 locale `.po` files and compiled to `.mo` via `scripts.sync_catalogs`):
  1. `"Current user processes"` (muted scope hint in `StatusPopup`)
  2. `"Current user processes (App Sandbox)"` (muted scope hint in `SystemStatusPanel`)
- **Reused existing `msgid`s** (already present in all 31 catalogs):
  `"Top Processes"`, `"Running Applications"`, `"Activity Monitor"`, `"View in Activity Monitor…"`, `"Quit %1"`, `"Force Quit %1"`, `"Bring to Front"`, `"Reveal in Finder"`.

---

## 6. Testing & Verification Strategy

### Go Tests (`src/atbsys-bridge/cmd/status/status_test.go`, `status_regression_test.go`)
- Add unit tests for `selectTopProcesses`: verifies union/dedup of CPU-top + RAM-top processes, tie-breaking/descending CPU sort, and that an idle high-memory process survives when >15 active CPU processes exist.
- On `darwin`: verify `collectNativeProcesses` returns non-empty processes with valid `PID > 0`, non-empty `Name`, `MemMB >= 0`, `CPUPct >= 0`, and executes cleanly on a second call without baseline drift; verify `ctx` cancellation stops first-frame wait promptly.
- Verify existing audit tests (`TestAuditSnapshotReturnsPartialAndCachesStaticProbes`, `TestAuditFailedMetricsExposeAvailability`) pass untouched.

### Python Tests (`tests/test_system_status_panel.py`, `tests/test_status_bar_widget.py`)
- Update sandbox tests in `tests/test_system_status_panel.py` that previously asserted `not hasattr(panel, "proc_section")`: assert `panel.bottom_tabs` exists with `Top Processes` (index 0, active by default) and `Running Applications` (index 1), and that `panel.update_status(snap)` populates `panel.proc_table` in sandbox mode.
- Add tests for:
  - `SystemStatusPanel` sandbox `proc_table` context menu: GUI PID (present in `_running_apps_by_pid`) offers `Quit`/`Force Quit`/`Bring to Front`/`Reveal in Finder`/`View in Activity Monitor…`; non-GUI PID offers only `View in Activity Monitor…`; neither shows `SIGTERM`/`SIGKILL`.
  - `RunningAppsWorker._fetch_apps()`: filters out `NSApplicationActivationPolicyProhibited` entries while keeping `Regular` and `Accessory`, does **not** call `TIFFRepresentation()`, and runs inside `autorelease_pool`.
  - `_populate_running_apps_table()`: uses `QTableWidgetItem.icon()` (no `cellWidget` in col 0) and caches icons by `bundle_path`.
  - `StatusPopup`: shows `proc_scope_label` when `is_sandboxed()` is `True`, hides it when `False`, updates `proc_table` with `snap.top_processes`, and updates labels in `retranslate_ui()`.

### Real Sandbox & Universal Binary Smoke Verification
- Rebuild `atbsys` Universal Binary via `scripts/build_atbsys_bridge.py` (`arm64` + `x86_64`, `CGO_ENABLED=1`, deployment target 12.0).
- Execute `atbsys status --once --json` under `sandbox-exec` with `APP_SANDBOX_CONTAINER_ID` set and equivalent `application.sb`/`appsandbox-common.sb` process rules: confirm `top_processes` contains live current-user apps and CLI/dev processes with non-zero CPU% and RAM, and zero sandbox violations in `log show`.
- Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_system_status_panel.py tests/test_status_bar_widget.py tests/test_sandbox_review_compliance.py tests/test_atbsys_bridge.py tests/test_atbsys_schemas.py -v`, full `tests/` suite, `go test ./...`, and `ruff check src`.

---

## 7. What's Left to the Builder

- Exact CGO C helper function names, buffer sizing heuristics, and `selectTopProcesses` slice pre-allocation details in `processes_darwin.go` / `metrics.go`.
- Exact Qt stylesheet styling / margins / `QGroupBox` `setFlat(True)` polish inside `QTabWidget` matching `SystemStatusPanel`'s visual tokens.
- Specific mock structure for PyObjC `NSRunningApplication` stubs in `tests/test_system_status_panel.py`.
