# Mac App Store Sandbox Top Processes & Running Applications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable zero-configuration, out-of-the-box Top Processes CPU% and RSS monitoring in Mac App Store sandbox builds across both `StatusPopup` ("System Overview") and `SystemStatusPanel` ("System Monitor"), while fixing `RunningAppsWorker`'s 30.8s icon-encoding freeze and filtering out `Prohibited` background noise.

**Architecture:** `src/atbsys-bridge/cmd/status/` adds a Darwin CGO process collector (`sysctl(KERN_PROC_UID)` + `proc_pidinfo(PROC_PIDTASKALLINFO)` + `proc_pidpath()`) routed automatically in App Sandbox builds and merged by CPU-top + RAM-top. In Python, `StatusPopup` displays a sandbox scope hint alongside the live Top 5 table, and `SystemStatusPanel` uses a `QTabWidget` in sandbox mode (`Top Processes` default + `Running Applications`) with a metadata-only `RunningAppsWorker` (`Regular` + `Accessory` policies only) and main-thread `QFileIconProvider` caching.

**Tech Stack:** Go 1.26 (`CGO_ENABLED=1`), Darwin `<sys/sysctl.h>` / `<libproc.h>` / `<mach/mach_time.h>`, Python 3.12+, PySide6 (Qt6), PyObjC (`AppKit`, `objc`), pytest, ruff, GNU gettext (`.po`/`.mo`).

**Spec:** [2026-11-22-sandbox-top-processes-design.md](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-11-22-sandbox-top-processes-design.md)

## Global Constraints

- Do NOT expose `Terminate Process (SIGTERM)`, `Force Kill Process (SIGKILL)`, or call `os.kill()` in App Sandbox mode (Guideline 2.4.5(v)).
- Do NOT call `proc_listallpids()`, cross-PID `proc_pid_rusage()`, or probe `root`/other-UID PIDs inside App Sandbox (`KERN_PROC_UID` only).
- Do NOT add entitlements or modify `scripts/entitlements.mas.plist` / `scripts/entitlements.helper.plist`, and do NOT use `dlsym` obfuscation.
- Do NOT call `NSImage.TIFFRepresentation()` or construct `QPixmap` on a background `QThread`.
- Preserve hermetic mock-`probeRunner` Go audit tests (`TestAuditSnapshotReturnsPartialAndCachesStaticProbes`, `TestAuditFailedMetricsExposeAvailability`).
- Universal Binary build (`arm64` + `x86_64`, `CGO_ENABLED=1`, `MACOSX_DEPLOYMENT_TARGET=12.0`) via `scripts/build_atbsys_bridge.py`.
- Keep `StatusSnapshot` / `ProcessInfo` JSON wire schema backward-compatible (`pid`, `name`, `cpu_pct`, `mem_mb`).
- Respect `frameTimeout` (750 ms) and `ctx.Done()` cancellation in `atbsys`.
- Annotate all Python functions with Python 3.12+ types and keep `conda run -n ATBCmder ruff check src` clean.
- Wrap 100% of new UI strings in `tr()`, update `retranslate_ui()`, and translate/compile all 31 locale catalogs via `scripts.sync_catalogs`.
- Do NOT stage or modify pre-existing untracked `docs/superpowers/specs/2026-11-14-column-visibility-order-design.md`.

## Review Focus

1. **PID reuse or non-monotonic Mach ticks**: Same PID reused by a newly spawned process (`pbi_start_tvsec`/`pbi_start_tvusec` mismatch) or `currTicks < prevTicks` must yield `0.0%` CPU rather than a multi-thousand-percent spike *(pinned in Task 1: `TestComputeProcessCPUPctAndPIDReuseGuard`)*.
2. **High-memory idle developer processes crowded out by >15 CPU-busy tasks**: `selectTopProcesses(all, 15, 15)` must keep top-RAM entries via deduplicated CPU-top + RAM-top union *(pinned in Task 1: `TestSelectTopProcessesMergesCPUAndMemory`)*.
3. **Context cancellation during initial 100ms sampling window**: When `lastAt.IsZero()` and `ctx` cancels early, `collectNativeProcesses(ctx)` must return immediately without completing the full 100ms sleep *(pinned in Task 1: `TestCollectNativeProcessesDarwin`)*.
4. **Context menu on sandboxed `Top Processes` before worker arrives or with empty `bundle_path`**: Right-clicking a PID absent from `_running_apps_by_pid` falls back to `View in Activity Monitor…`, and a GUI entry with `bundle_path == ""` disables `Reveal in Finder` with zero `SIGTERM`/`SIGKILL` *(pinned in Task 3: `test_sandbox_proc_context_menu_gui_vs_cli_and_empty_bundle`)*.
5. **Missing `.app` paths, unit-test `icon_pixmap` overrides, and unbounded icon cache growth**: `_resolve_app_icon` uses `icon_pixmap` if supplied, falls back to `SP_FileIcon` on missing paths, and caps `_app_icon_cache` at 512 entries while `RunningAppsWorker` never calls `TIFFRepresentation()` *(pinned in Task 4: `test_running_apps_worker_filters_prohibited_and_skips_tiff` & `test_running_apps_table_uses_item_icon_and_bounded_cache`)*.

---

### Task 1: Go `atbsys` Native Darwin Process Collector, Dual-Criterion Selection & Sandbox Routing

**Files:**
- Create: `src/atbsys-bridge/cmd/status/processes_darwin.go`
- Create: `src/atbsys-bridge/cmd/status/processes_other.go`
- Modify: `src/atbsys-bridge/cmd/status/probe.go:56-72`
- Modify: `src/atbsys-bridge/cmd/status/metrics.go:48-75`
- Test: `src/atbsys-bridge/cmd/status/status_test.go`

**Interfaces:**
- Produces (package `status`):
  - `rawProcSample` struct (`pid int`, `startSec uint64`, `startUsec uint64`, `totalTicks uint64`) and `processTracker` struct (`sync.Mutex`, `samples map[int]rawProcSample`, `lastAt time.Time`) stored on `collector`.
  - `collector.nativeProcesses func(context.Context) ([]ProcessInfo, float64, bool)` — set to `c.collectNativeProcesses` when `newCollector(nil)` is called, left `nil` when a custom non-nil `probeRunner` is injected.
  - `isSandboxedProcessEnv() bool` — returns `runtime.GOOS == "darwin" && (os.Getenv("APP_SANDBOX_CONTAINER_ID") != "" || strings.Contains(os.Getenv("HOME"), "/Library/Containers/"))`.
  - `selectTopProcesses(all []ProcessInfo, cpuLimit, memLimit int) []ProcessInfo` — merges top `cpuLimit` by `CPUPct` and top `memLimit` by `MemMB`, deduplicated by `PID`, final sort by `(CPUPct desc, MemMB desc, PID asc)`.
  - `computeProcessCPUPct(prev, curr rawProcSample, okPrev bool, elapsedNS int64, tickToNS float64, maxPct float64) float64` — validates matching `(startSec, startUsec)` and monotonic ticks, clamps to `[0, maxPct]`, rounds to 1 decimal.
  - `(c *collector) collectNativeProcesses(ctx context.Context) ([]ProcessInfo, float64, bool)` — implemented via Darwin CGO in `processes_darwin.go` and returning `nil, 0, false` in `processes_other.go`.

- [ ] **Step 1: Write failing Go unit tests in `src/atbsys-bridge/cmd/status/status_test.go`**

Add tests pinning dual-criterion merging, PID reuse/monotonic guards, routing/hermetic mock isolation, and Darwin native collection + cancellation:
- `TestSelectTopProcessesMergesCPUAndMemory`: feed 20 synthetic `ProcessInfo` rows where PIDs 1–16 have `CPUPct` 16.0..1.0 and `MemMB` 10.0, while PID 999 has `CPUPct = 0.0` and `MemMB = 4096.0`. Assert `selectTopProcesses(rows, 15, 15)` returns 16 unique entries, includes PID 999, contains no duplicate PIDs, and orders by `CPUPct` desc then `MemMB` desc.
- `TestComputeProcessCPUPctAndPIDReuseGuard`: assert normal delta returns expected rounded percentage, clamped to `maxPct`; assert changed `startSec`/`startUsec` returns `0.0`; assert `curr.totalTicks < prev.totalTicks` returns `0.0`; assert `elapsedNS < 50_000_000` returns `0.0`.
- `TestProcessesRoutingSandboxAndFallback`:
  - With `t.Setenv("APP_SANDBOX_CONTAINER_ID", "com.test.app")` and `c := newCollector(psFailRunner)` where `c.nativeProcesses` returns stubbed rows, assert `/bin/ps` is never called (`psCalls == 0`) and stubbed rows are returned.
  - Outside sandbox (`APP_SANDBOX_CONTAINER_ID=""` and `HOME=/tmp/non-container`), assert `/bin/ps` failure invokes `c.nativeProcesses` fallback, whereas `psSuccessRunner` uses `/bin/ps` via `selectTopProcesses`.
  - With `c := newCollector(psFailRunner)` (leaving `c.nativeProcesses == nil`), assert `processes()` returns `ok == false` (verifying mock audit hermeticity).
- `TestCollectNativeProcessesDarwin` (build-tagged `darwin && cgo` or guarded by `runtime.GOOS == "darwin"`): invoke `collectNativeProcesses` twice on `newCollector(nil)` and verify `ok == true`, `len(procs) > 0`, every row has `PID > 0`, `Name != ""`, `MemMB >= 0`, `CPUPct >= 0`; also verify pre-cancelled `ctx` aborts the 100ms baseline wait within `< 50ms`.

- [ ] **Step 2: Run Go tests to verify they fail**

Run: `cd src/atbsys-bridge && go test ./cmd/status/... -v`
Expected: FAIL with compile errors (`undefined: selectTopProcesses`, `undefined: computeProcessCPUPct`, etc.).

- [ ] **Step 3: Add `processTracker` and `nativeProcesses` field on `collector` in `src/atbsys-bridge/cmd/status/probe.go:56-72`**

Add `procs processTracker` and `nativeProcesses func(context.Context) ([]ProcessInfo, float64, bool)` to `collector`. In `newCollector(run probeRunner)`: when `run == nil`, set `run = runSystemProbe` and initialize `c.nativeProcesses = c.collectNativeProcesses`; when `run != nil`, keep `c.nativeProcesses = nil`.

- [ ] **Step 4: Implement `selectTopProcesses` and sandbox/fallback routing in `src/atbsys-bridge/cmd/status/metrics.go:48-75`**

Refactor `collector.processes(ctx)` to route sandboxed runs (`isSandboxedProcessEnv() && c.nativeProcesses != nil`) straight to `c.nativeProcesses(ctx)`; otherwise parse all valid rows from `/bin/ps -arcwwwxo pid,%cpu,rss,comm` (summing `totalCPU` over all valid rows) and pass through `selectTopProcesses(allProcs, 15, 15)`, falling back to `c.nativeProcesses(ctx)` if `/bin/ps` errors or yields zero valid rows.

- [ ] **Step 5: Implement `processes_darwin.go` (`//go:build darwin && cgo`) and `processes_other.go` (`//go:build !darwin || !cgo`)**

In `processes_darwin.go`:
- Include `<sys/sysctl.h>`, `<libproc.h>`, `<mach/mach_time.h>`, `<unistd.h>`, `<stdlib.h>` and small C helper functions accessing `struct kinfo_proc.kp_proc.p_pid` and `struct proc_taskallinfo` fields directly (no hardcoded byte offsets).
- Enumerate UID PIDs via `sysctl({CTL_KERN, KERN_PROC, KERN_PROC_UID, int(getuid())})` with up to 3 `ENOMEM` retries.
- Query `proc_pidinfo(pid, PROC_PIDTASKALLINFO, ...)` per PID; take initial 100ms context-cancellable second sample when `c.procs.lastAt.IsZero()`.
- Compute `CPUPct` via `computeProcessCPUPct` using `mach_timebase_info` (`sync.Once`), clamp to `float64(runtime.NumCPU()) * 100.0`, prune exited PIDs from `c.procs.samples`.
- Select winners via `selectTopProcesses(all, 15, 15)`, then resolve full executable names via `proc_pidpath(pid, ...)` -> `filepath.Base(path)` with fallback to `pbi_name` / `pbi_comm`.

- [ ] **Step 6: Run Go unit tests & audit regressions to verify pass**

Run:
```bash
cd src/atbsys-bridge && go test ./... -v
QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/codereview/20261024_133805/test_status_regressions.py -v
```
Expected: All Go tests and audit regressions PASS.

- [ ] **Step 7: Commit Task 1**

```bash
git add src/atbsys-bridge/cmd/status/processes_darwin.go src/atbsys-bridge/cmd/status/processes_other.go src/atbsys-bridge/cmd/status/probe.go src/atbsys-bridge/cmd/status/metrics.go src/atbsys-bridge/cmd/status/status_test.go
git commit -m "feat(atbsys): add sandbox-safe Darwin CGO process collector and top CPU/RAM merge"
```

---

### Task 2: `StatusPopup` ("System Overview") Sandbox Scope Hint

**Files:**
- Modify: `src/atbcmder/ui/system_tools/status_popup.py:30-35,205-215,417-430`
- Test: `tests/test_status_bar_widget.py`

**Interfaces:**
- Produces: `StatusPopup.proc_scope_label: QLabel` displaying `tr("Current user processes")`, visible iff `is_sandboxed()`, refreshed in `retranslate_ui()`.

- [ ] **Step 1: Write failing tests in `tests/test_status_bar_widget.py`**

Add two tests at the end of `tests/test_status_bar_widget.py`:
- `test_status_popup_sandbox_scope_label_and_processes(qapp, monkeypatch)`: patch `atbcmder.ui.system_tools.status_popup.is_sandboxed` to `lambda: True`, construct `StatusPopup()`, call `popup.show()` or inspect `not popup.proc_scope_label.isHidden()`, assert `"Current user processes"` in `popup.proc_scope_label.text()`, feed `StatusSnapshot(top_processes=[ProcessInfo(pid=77, name="python3", cpu_pct=18.5, mem_mb=256.0)])`, assert `popup.proc_table.rowCount() == 1` and `"python3"` in `popup.proc_table.item(0, 1).text()`, call `popup.retranslate_ui()` and re-assert non-empty scope text; close popup.
- `test_status_popup_non_sandbox_hides_scope_label(qapp, monkeypatch)`: patch `is_sandboxed` to `lambda: False`, construct `StatusPopup()`, assert `popup.proc_scope_label.isHidden() is True`; close popup.

- [ ] **Step 2: Run tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_status_bar_widget.py -k "scope_label" -v`
Expected: FAIL with `AttributeError: 'StatusPopup' object has no attribute 'proc_scope_label'`.

- [ ] **Step 3: Implement `proc_scope_label` in `src/atbcmder/ui/system_tools/status_popup.py`**

- Import `is_sandboxed` from `atbcmder.platform.macos_sandbox`.
- In `_build_ui()` (lines 205–211), place `self.proc_title_label` and `self.proc_scope_label = QLabel(tr("Current user processes"))` (styled `"color: gray; font-size: 11px;"`, `self.proc_scope_label.setVisible(is_sandboxed())`) inside a `QHBoxLayout` (`proc_header_row`) with `addStretch()` between them, then add `proc_header_row` to `card_layout`.
- In `retranslate_ui()`, call `self.proc_scope_label.setText(tr("Current user processes"))`.

- [ ] **Step 4: Run `test_status_bar_widget.py` to verify pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_status_bar_widget.py -v`
Expected: All tests in `test_status_bar_widget.py` PASS.

- [ ] **Step 5: Commit Task 2**

```bash
git add src/atbcmder/ui/system_tools/status_popup.py tests/test_status_bar_widget.py
git commit -m "feat(status_popup): show current-user process scope indicator in sandbox mode"
```

---

### Task 3: `SystemStatusPanel` Sandbox Dual-Tab `Top Processes` & Smart Compliant Context Menu

**Files:**
- Modify: `src/atbcmder/ui/system_tools/system_status_panel.py:345-455,515-525,934-1007,1266-1344,1383-1427`
- Test: `tests/test_system_status_panel.py:367-436,525-575`

**Interfaces:**
- Consumes: `RunningAppInfo` (`atbcmder.ui.system_tools.system_status_panel`)
- Produces:
  - `SystemStatusPanel.bottom_tabs: QTabWidget` (created when `is_sandboxed()`, `objectName = "statusBottomTabs"`, Tab 0 = `self.proc_section`, Tab 1 = `self.apps_section`).
  - `SystemStatusPanel.proc_scope_label: QLabel` (`tr("Current user processes (App Sandbox)")`, visible iff `is_sandboxed()`).
  - `SystemStatusPanel._running_apps_by_pid: dict[int, RunningAppInfo]` updated by `slot_apps_updated()`.

- [ ] **Step 1: Update and add failing tests in `tests/test_system_status_panel.py`**

- Update `test_system_status_panel_sandboxed_mode` and `test_sandbox_mode_shows_running_apps_card`: assert `hasattr(panel, "bottom_tabs")`, `panel.bottom_tabs.count() == 2`, `panel.bottom_tabs.currentIndex() == 0`, `hasattr(panel, "proc_section")`, `hasattr(panel, "apps_section")`, `not panel.proc_scope_label.isHidden()`, and calling `panel.update_status(StatusSnapshot(top_processes=[ProcessInfo(pid=42, name="node", cpu_pct=12.0, mem_mb=200.0)]))` populates `panel.proc_table.rowCount() == 1`.
- Update `test_non_sandbox_mode_unchanged`: assert `hasattr(panel, "proc_section")`, `not hasattr(panel, "apps_section")`, `not hasattr(panel, "bottom_tabs")`, and `panel.proc_scope_label.isHidden() is True`.
- Update `test_running_apps_retranslate_ui`: also assert `panel.bottom_tabs.tabText(0)` and `panel.bottom_tabs.tabText(1)` and `panel.proc_scope_label.text()` are non-empty after `panel.retranslate_ui()`.
- Add `test_sandbox_proc_context_menu_gui_vs_cli_and_empty_bundle(qapp, monkeypatch)`:
  - With `is_sandboxed` patched to `True`, verify `_create_process_context_menu(999, "python3")` (PID absent from `_running_apps_by_pid`) contains `"View in Activity Monitor…"` and neither `"SIGTERM"` nor `"SIGKILL"`.
  - Feed `panel.slot_apps_updated([RunningAppInfo(name="TextEdit", pid=500, bundle_id="com.apple.TextEdit", bundle_path=""), RunningAppInfo(name="Finder", pid=501, bundle_id="com.apple.finder", bundle_path="/System/Library/CoreServices/Finder.app")])`.
  - Verify `_create_process_context_menu(501, "Finder")` contains `"Quit Finder"`, `"Force Quit Finder"`, `"Bring to Front"`, `"Reveal in Finder"` (enabled), `"View in Activity Monitor…"`, and zero `"SIGTERM"`/`"SIGKILL"`.
  - Verify `_create_process_context_menu(500, "TextEdit")` disables the `"Reveal in Finder"` action when `bundle_path == ""`.

- [ ] **Step 2: Run `test_system_status_panel.py` to verify tests fail**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_system_status_panel.py -k "sandbox" -v`
Expected: FAIL (`AssertionError` on missing `bottom_tabs` / `proc_section` / `proc_scope_label` / context menu items).

- [ ] **Step 3: Implement dual-tab layout, scope hint, `_update_processes` unlock, and smart sandbox context menu in `src/atbcmder/ui/system_tools/system_status_panel.py`**

- Import `QTabWidget` from `PySide6.QtWidgets`.
- Unify `SystemStatusPanel.__init__` window geometry to `self.resize(1020, 780)` and `self.setMinimumSize(880, 640)`; initialize `self._running_apps_by_pid: dict[int, RunningAppInfo] = {}`.
- In `_build_ui()`: when `is_sandboxed()`, construct `self.bottom_tabs = QTabWidget()` (`objectName = "statusBottomTabs"`), add `self.proc_section = self._create_processes_card()` as Tab 0 (`tr("Top Processes")`) and `self.apps_section = self._create_running_apps_card()` as Tab 1 (`tr("Running Applications")`), and add `self.bottom_tabs` to `main_layout` with stretch `1`. Non-sandbox branch unchanged.
- In `_create_processes_card()`: add `self.proc_scope_label = QLabel(tr("Current user processes (App Sandbox)"))` (styled `"color: gray; font-size: 11px;"`, `self.proc_scope_label.setVisible(is_sandboxed())`) to `search_layout`.
- In `_update_processes()`: replace `if is_sandboxed(): return` with `if not hasattr(self, "proc_table"): return`.
- In `slot_apps_updated(apps)`: update `self._running_apps_by_pid = {a.pid: a for a in apps if isinstance(a, RunningAppInfo) and a.pid > 0}` before `_populate_running_apps_table(apps)`.
- In `_create_process_context_menu(pid, name)`: when `is_sandboxed()`, if `app_info := self._running_apps_by_pid.get(pid)` is found, populate `Quit %1`, `Force Quit %1`, separator, `Bring to Front`, `Reveal in Finder` (disabled if `not app_info.bundle_path`), separator, `View in Activity Monitor…`; else populate `View in Activity Monitor…`. Keep non-sandbox `SIGTERM`/`SIGKILL` branch untouched.
- In `retranslate_ui()`: update `self.proc_scope_label.setText(tr("Current user processes (App Sandbox)"))` and, when `hasattr(self, "bottom_tabs")`, update `setTabText(0, tr("Top Processes"))` and `setTabText(1, tr("Running Applications"))`.

- [ ] **Step 4: Run `test_system_status_panel.py` and `test_sandbox_review_compliance.py` to verify pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_system_status_panel.py tests/test_sandbox_review_compliance.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 3**

```bash
git add src/atbcmder/ui/system_tools/system_status_panel.py tests/test_system_status_panel.py
git commit -m "feat(system_status_panel): add sandbox Top Processes tab and compliant GUI/CLI context menu"
```

---

### Task 4: Fix `RunningAppsWorker` Performance, Thread Safety & `Prohibited` Filtering

**Files:**
- Modify: `src/atbcmder/ui/system_tools/system_status_panel.py:12-69,88-235,460-628`
- Test: `tests/test_system_status_panel.py`

**Interfaces:**
- Consumes: `RunningAppInfo` (`atbcmder.ui.system_tools.system_status_panel`)
- Produces:
  - Metadata-only `RunningAppsWorker._fetch_apps() -> list[RunningAppInfo]` filtered to `NSApplicationActivationPolicyRegular` and `NSApplicationActivationPolicyAccessory` inside `objc.autorelease_pool()` (leaving `icon_pixmap=None`).
  - `SystemStatusPanel._resolve_app_icon(app_info: RunningAppInfo) -> QIcon` (honors pre-supplied `app_info.icon_pixmap`, otherwise uses `QFileIconProvider` with `_app_icon_cache: dict[str, QIcon]` bounded to 512 entries, falling back to `SP_FileIcon`).

- [ ] **Step 1: Write failing tests in `tests/test_system_status_panel.py`**

Add tests pinning policy filtering, zero worker-thread TIFF/QPixmap usage, `item.icon()` rendering, and bounded icon caching:
- `test_running_apps_worker_filters_prohibited_and_skips_tiff(monkeypatch)`:
  - Create fake `NSWorkspace` returning 3 fake `NSRunningApplication` stubs with policies `0` (`Regular`), `1` (`Accessory`), and `2` (`Prohibited`) whose `.icon()` raises `AssertionError("TIFF/icon must not be called in worker")`.
  - Inject fake `AppKit` / `objc` (`autorelease_pool` context manager tracking entry/exit) into `sys.modules` and patch `sys.platform = "darwin"`.
  - Call `RunningAppsWorker()._fetch_apps()` and assert: only the 2 `Regular`/`Accessory` apps are returned (`Prohibited` excluded), `icon_pixmap is None`, `bundle_path` populated, and `autorelease_pool` was entered and exited.
- `test_running_apps_table_uses_item_icon_and_bounded_cache(qapp, monkeypatch, tmp_path)`:
  - Under `is_sandboxed == True`, supply `RunningAppInfo` rows (one with explicit `QPixmap(16, 16)` `icon_pixmap`, one with missing `bundle_path`, one with existing temp `.app` dir and mocked `panel._icon_provider.icon` call counter).
  - Call `slot_apps_updated(rows)` twice and assert: `panel.apps_table.cellWidget(r, 0) is None` for all rows, `panel.apps_table.item(r, 0).icon().isNull() is False`, and `panel._icon_provider.icon` was called only once for the repeated `bundle_path`.
  - Feed `520` unique `bundle_path` entries through `panel._resolve_app_icon(...)` and assert `len(panel._app_icon_cache) <= 512`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_system_status_panel.py -k "filters_prohibited or bounded_cache" -v`
Expected: FAIL (`_extract_icon_pixmap` / `setCellWidget` / missing `_resolve_app_icon` / `Prohibited` row included).

- [ ] **Step 3: Refactor `RunningAppsWorker` and `_populate_running_apps_table` in `src/atbcmder/ui/system_tools/system_status_panel.py`**

- Import `QFileInfo`, `QSize` (`PySide6.QtCore`), `QIcon` (`PySide6.QtGui`), `QFileIconProvider` (`PySide6.QtWidgets`); remove unused `QImage` / worker-thread `QPixmap` dependency if no longer used elsewhere in file (check references first before removing any import!).
- In `RunningAppsWorker.run()` and `_fetch_apps()`: log unexpected exceptions with `logger.warning(...)` instead of `logger.debug(...)`.
- In `RunningAppsWorker._fetch_apps()`:
  - Wrap `AppKit` queries in `objc.autorelease_pool()` (using `contextlib.nullcontext()` if `import objc` raises `ImportError`).
  - Keep **only** `policy in (NSApplicationActivationPolicyRegular, NSApplicationActivationPolicyAccessory)` (drop `NSApplicationActivationPolicyProhibited`).
  - Populate `RunningAppInfo` with `icon_pixmap=None` and `bundle_path`; delete `_extract_icon_pixmap()` completely.
- In `_create_running_apps_card()`: initialize `self._icon_provider = QFileIconProvider()`, `self._app_icon_cache: dict[str, QIcon] = {}`, and call `self.apps_table.setIconSize(QSize(20, 20))`.
- Add `_resolve_app_icon(self, app_info: RunningAppInfo) -> QIcon`: return `QIcon(app_info.icon_pixmap)` if provided; else cache/fetch via `self._icon_provider.icon(QFileInfo(app_info.bundle_path))` (evicting oldest key via `next(iter(self._app_icon_cache))` when `len >= 512`), falling back to `self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)`.
- In `_populate_running_apps_table()`: replace `setCellWidget(row, 0, QLabel)` with a non-editable reused `QTableWidgetItem` whose `.setIcon(self._resolve_app_icon(app_info))` is updated in-place.

- [ ] **Step 4: Run `test_system_status_panel.py` to verify pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_system_status_panel.py -v`
Expected: All tests in `test_system_status_panel.py` PASS.

- [ ] **Step 5: Commit Task 4**

```bash
git add src/atbcmder/ui/system_tools/system_status_panel.py tests/test_system_status_panel.py
git commit -m "fix(system_status_panel): eliminate RunningAppsWorker 30s freeze and filter Prohibited extensions"
```

---

### Task 5: i18n Catalog Synchronization & Compilation Across All 31 Locales

**Files:**
- Modify: `src/atbcmder/locale/atbcmder.pot`
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po` (all 31 locales)
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo` (all 31 locales)

- [ ] **Step 1: Regenerate `.pot` and sync missing entries to all `.po` files**

Run: `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`
Expected: `[pot     ]` prints updated msgid count; `"Current user processes"` and `"Current user processes (App Sandbox)"` appear in `src/atbcmder/locale/atbcmder.pot`.

- [ ] **Step 2: Populate idiomatic translations for all 31 locales and compile `.mo` files**

Use `scripts.sync_catalogs.sync_catalog(po_path, template, translations)` (via a one-off invocation or scratch helper — do not leave stray scripts in the repo) to fill idiomatic, natural translations for both `"Current user processes"` and `"Current user processes (App Sandbox)"` across all 31 locales (`ar`, `be`, `bg`, `ca`, `cs`, `da`, `de`, `el`, `es`, `fr`, `hr`, `hu`, `it`, `ja`, `ko`, `nb`, `nl`, `nn`, `pl`, `pt`, `pt_BR`, `ro`, `ru`, `sk`, `sl`, `sr`, `sr@latin`, `tr`, `uk`, `zh_CN`, `zh_TW`) and recompile `.mo` files.
*(Note: for `zh_CN` use `"当前用户进程"` and `"当前用户进程（App Sandbox）"`; for `zh_TW` use `"目前使用者程序"` and `"目前使用者程序（App Sandbox）"`.)*

- [ ] **Step 3: Verify `.mo` compilation via `gettext.GNUTranslations`**

Run:
```bash
PYTHONPATH=src:. conda run -n ATBCmder python -c '
import gettext
from pathlib import Path
msgids = ("Current user processes", "Current user processes (App Sandbox)")
for mo in sorted(Path("src/atbcmder/locale").glob("*/LC_MESSAGES/atbcmder.mo")):
    with mo.open("rb") as f:
        trans = gettext.GNUTranslations(f)
    for m in msgids:
        got = trans.gettext(m)
        assert got and got != m, f"Untranslated {m!r} in {mo}"
print("All 31 locales verified.")
'
```
Expected: `All 31 locales verified.` with zero assertion errors.

- [ ] **Step 4: Commit Task 5**

```bash
git add src/atbcmder/locale/atbcmder.pot src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo
git commit -m "i18n: translate sandbox top processes scope indicators across all 31 locales"
```

---

### Task 6: Universal `atbsys` Build, Sandbox Smoke Verification & Full Test/Lint Gate

**Files:**
- No committed source changes (rebuilds local `src/atbsys-bridge/bin/atbsys`, which is gitignored under `.gitignore:59`).

- [ ] **Step 1: Build and verify Universal Binary `atbsys` (`arm64` + `x86_64`, `CGO_ENABLED=1`, deployment 12.0)**

Run: `conda run -n ATBCmder python scripts/build_atbsys_bridge.py --arch universal --output src/atbsys-bridge/bin/atbsys`
Expected: Exits 0; verifies `lipo -archs` equals `arm64 x86_64` and `minos 12.0` on both slices.

- [ ] **Step 2: Smoke-test compiled `atbsys` inside `sandbox-exec` with `APP_SANDBOX_CONTAINER_ID`**

Run:
```bash
APP_SANDBOX_CONTAINER_ID=com.aitobox.atbcmder sandbox-exec -p '(version 1) (deny default) (import "system.sb") (import "appsandbox-common.sb") (appsandbox-process-common) (allow file-read*) (allow process-exec)' ./src/atbsys-bridge/bin/atbsys status --once --json
```
Expected: Valid JSON containing non-empty `"top_processes"` array (`len >= 5`) with non-zero CPU% and RAM entries for current-user apps/processes, exit code 0, and zero sandbox violations for `atbsys` in `log show --last 1m --predicate 'eventMessage CONTAINS "Sandbox:"'`.

- [ ] **Step 3: Run targeted Go tests, pytest suite, and CI `ruff` lint gate**

Run:
```bash
cd src/atbsys-bridge && go test ./... -v
QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_system_status_panel.py tests/test_status_bar_widget.py tests/test_sandbox_review_compliance.py tests/test_atbsys_bridge.py tests/test_atbsys_schemas.py tests/codereview/20261024_133805/test_status_regressions.py -v
conda run -n ATBCmder ruff check src
```
Expected: All Go tests pass, all targeted pytest tests pass, `ruff check src` passes with 0 errors.

- [ ] **Step 4: Run full pytest suite before completion**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
Expected: Full test suite passes with zero regressions; `git status -s` shows no uncommitted changes to tracked files (only pre-existing untracked `docs/superpowers/specs/2026-11-14-column-visibility-order-design.md`).
