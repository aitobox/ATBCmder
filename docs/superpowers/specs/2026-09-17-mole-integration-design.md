# Design Specification: Integrating Mole System Tools into ATBCmder

**Date**: 2026-09-17  
**Status**: Approved (Brainstorming Phase)  
**Target Repo**: ATBCmder (Python 3.12+ / PySide6)  
**Reference Project**: [tw93/Mole](https://github.com/tw93/mole)

---

## 1. Overview & Objectives

[tw93/Mole](https://github.com/tw93/mole) is an all-in-one macOS system maintenance and monitoring tool combining deep cleaning, app uninstallation, disk analysis, and live system monitoring.

The goal of this project is to integrate the core capabilities of Mole into **ATBCmder** as native PySide6 UI components with full integration into ATBCmder's menus, main toolbar, and file panels.

### Key Objectives
1. **Source Reuse (Approach B)**: Maximize reuse of Mole's Go source (`cmd/status`, `cmd/analyze`) and safety-tested Shell scripts (`lib/clean/*.sh`, `lib/uninstall/*.sh`) via a compiled binary bridge (`mole-bridge`).
2. **Seamless UI Integration**:
   - **Compact Toolbar Widget**: Real-time mini CPU/MEM/NET dashboard pinned to the right side of the main toolbar.
   - **Floating Popup**: Click the toolbar widget to pop up a frameless live dashboard.
   - **Full Windows**: Dedicated windows for System Status, Disk Analysis (with Treemap), Deep Cleaning, and App Uninstallation.
   - **Context Menu Hook**: Right-click any directory in file panels to trigger "Analyze Disk Usage...".
3. **Safety First**: Mandatory two-stage workflows (scan/dry-run -> review -> explicit user confirmation -> execute) for all destructive actions.

---

## 2. Architecture: Approach B (Go Binary Bridge)

```
ATBCmder (PySide6 / Python 3.12+)
│
├── Main Toolbar / Menu / Context Menu
│   ├── StatusBarWidget (Toolbar right side: CPU/MEM/NET mini gauges)
│   │     └── On Click -> StatusPopup (Frameless floating HUD)
│   └── Tools Menu & Context Menu
│         ├── SystemStatusPanel (Full HUD & Top Processes)
│         ├── DiskAnalyzePanel (Treeview + TreemapWidget)
│         ├── CleanPanel (Category list + dry-run + progress)
│         └── UninstallPanel (App list + remnant preview + removal)
│
├── Python Bridge Layer (`src/atbcmder/core/mole/`)
│   ├── bridge.py           <- MoleBridge (QObject, manages QProcess & JSON streams)
│   ├── schemas.py          <- Type-safe Dataclasses (StatusSnapshot, AnalyzeNode, etc.)
│   └── bridge_installer.py <- Binary resolver & on-demand build/cache manager
│
└── mole-bridge/ (Go, vendored in repo)
    ├── main.go             <- CLI subcommands dispatcher
    ├── cmd/status/         <- Status monitor streaming JSON lines
    ├── cmd/analyze/        <- Disk analyzer emitting directory tree JSON
    ├── cmd/clean/          <- Shell execution wrapper with progress JSON
    └── cmd/uninstall/      <- App scanner & remnant resolver with progress JSON
```

---

## 3. Communication Protocol (mole-bridge CLI & JSON Schemas)

`mole-bridge` communicates with the Python process via standard I/O using Newline-Delimited JSON (`ndjson`) or single-shot JSON documents.

### 3.1 Subcommands

| Subcommand | Output Format | Description |
|---|---|---|
| `mole-bridge status [--interval 1]` | Streaming `ndjson` (1 line/sec) | CPU, memory, disk, network, GPU, battery, top processes |
| `mole-bridge analyze <path> [--json]` | Single JSON object | Hierarchical directory tree with sizes and insights |
| `mole-bridge clean --dry-run` | JSON array | List of cleanable categories, paths, item counts, sizes |
| `mole-bridge clean --execute <paths...>` | Streaming `ndjson` | Execution progress (`clean_progress`, `clean_done`) |
| `mole-bridge uninstall --list` | Single JSON object | List of installed applications, bundle IDs, and sizes |
| `mole-bridge uninstall --dry-run <app>` | Single JSON object | Remnant files and associated disk space for given app |
| `mole-bridge uninstall --execute <app>` | Streaming `ndjson` | Uninstall progress and result |
| `mole-bridge version` | Single JSON object | Bridge version, git commit, and compatibility version |

### 3.2 Key JSON Schemas

#### Status Stream (`status`)
```json
{
  "type": "status",
  "ts": 1726574170,
  "cpu": {"usage": 12.3, "cores": 10, "model": "Apple M3 Pro"},
  "memory": {"used_gb": 14.2, "total_gb": 18.0, "pressure": "nominal"},
  "disk": [{"mount": "/", "used_gb": 312.4, "total_gb": 994.6}],
  "network": {"rx_bps": 1024000, "tx_bps": 512000, "interface": "en0"},
  "gpu": {"usage": 5.0, "model": "Apple M3 Pro"},
  "battery": {"pct": 82, "charging": false, "health": "normal"},
  "top_processes": [
    {"pid": 1234, "name": "Xcode", "cpu_pct": 43.2, "mem_mb": 2150.4}
  ]
}
```

#### Disk Analysis Tree (`analyze`)
```json
{
  "type": "analyze",
  "root": "/Users/user",
  "total_bytes": 536870912000,
  "nodes": [
    {
      "path": "Downloads",
      "bytes": 21474836480,
      "children": [
        {"path": "installer.dmg", "bytes": 8589934592, "is_file": true}
      ]
    }
  ],
  "insights": [
    "Downloads folder accounts for 40% of scanned space",
    "Found 3 files larger than 1GB"
  ]
}
```

#### Clean Items (`clean --dry-run`)
```json
{
  "type": "clean_scan",
  "categories": [
    {
      "id": "user_caches",
      "name": "User App Caches",
      "risk": "safe",
      "items": 18,
      "size_bytes": 2576980377,
      "paths": ["/Users/user/Library/Caches/..."]
    }
  ],
  "total_bytes": 5476083302
}
```

---

## 4. Python Architecture & Components

### 4.1 `MoleBridge` (`src/atbcmder/core/mole/bridge.py`)
- Manages `QProcess` instances without blocking the Qt event loop.
- Manages separate process lifecycles:
  - **Status Worker**: Long-running single process, restarted automatically up to 3 times on crash.
  - **Analyze Worker**: One-shot, cancels prior running instance if a new path is requested.
  - **Clean / Uninstall Worker**: One-shot, non-reentrant while active.
- Emits Qt signals:
  - `status_updated(StatusSnapshot)`
  - `analyze_ready(AnalyzeTree)`
  - `clean_scan_completed(list[CleanCategory])`
  - `clean_progress(int, int, int)` (done, total, freed_bytes)
  - `clean_completed(int)`
  - `uninstall_apps_loaded(list[AppInfo])`
  - `uninstall_preview_ready(UninstallPreview)`
  - `uninstall_progress(str, int, int)`
  - `uninstall_completed(str, int, bool)`
  - `error_occurred(BridgeError)`
  - `bridge_unavailable(str)`

### 4.2 `MoleBridgeInstaller` (`src/atbcmder/core/mole/bridge_installer.py`)
- Searches for compiled binary in `~/.local/share/atbcmder/bin/mole-bridge` or adjacent bundle paths.
- If missing, checks for `go` compiler and executes background build from `mole-bridge/`.
- If build fails or `go` is missing, prompts user with actionable fallback.

---

## 5. UI Components & Visual Layout

### 5.1 `StatusBarWidget` (Main Toolbar Right Side)
- Compact gauge placed on the right corner of ATBCmder's top toolbar.
- Width: ~220px, Height: matches toolbar buttons (~26px).
- Elements:
  - CPU usage: Mini bar (height: 4px) + "12%" label.
  - Memory usage: Mini bar + "79%" label.
  - Network I/O: Compact string `↓1.2M ↑450K`.
- Dynamic color coding:
  - `< 75%`: Accent/Theme primary
  - `75% - 90%`: Warning orange
  - `> 90%`: Critical red
- Click event: Opens `StatusPopup`.

### 5.2 `StatusPopup` (Floating Frameless HUD)
- Window flags: `Qt.Tool | Qt.FramelessWindowHint`.
- Positioned directly below (or above) the `StatusBarWidget`.
- Dismisses when clicking outside (`QApplication.focusChanged` / window deactivation).
- Contents:
  - Gauges for CPU, Memory, GPU, Battery.
  - Disk partitions usage list.
  - Network rate & current primary interface.
  - Top 5 processes table (Name, CPU%, Memory).
  - Bottom button: "Open Full System Monitor ->" opening `SystemStatusPanel`.

### 5.3 `DiskAnalyzePanel`
- Left: `QTreeView` displaying folders sorted descending by size, supporting lazy fetch (`canFetchMore`).
- Right: Custom `TreemapWidget` (squarified treemap layout algorithm) rendering color-coded tiles proportional to file/folder size.
- Cross-selection: Clicking a tile in `TreemapWidget` highlights corresponding node in `QTreeView` and vice-versa.
- Actions: "Reveal in Finder", "Move to Trash" (via macOS trash API), "Open in ATBCmder Panel".

### 5.4 `CleanPanel`
- Two-stage execution:
  1. **Scan Stage**: Displays categories with checkbox, item count, and reclaimable bytes. High-risk items (e.g., Xcode runtimes) are unselected by default with warning badges.
  2. **Execute Stage**: Disabled input, continuous progress bar, step label ("Cleaning Safari Caches..."), and live cumulative freed storage counter.
- Whitelist management button persisting exclusions to `~/.config/mole/whitelist`.

### 5.5 `UninstallPanel`
- Searchable list of installed `/Applications` and `~/Applications`.
- Shows app icon, name, version, and total footprint (Bundle size + remnant estimate).
- Selection triggers dry-run showing exact list of related preferences, caches, LaunchAgents, and application support folders.
- Strict confirmation dialog before removal. Option to "Delete App & Remnants" or "Delete Orphan Remnants Only".

---

## 6. Main ATBCmder Integration Hooks

1. **Main Toolbar (`src/atbcmder/ui/main_window.py`)**:
   - Add `StatusBarWidget` at the end of the top toolbar (`addStretch` -> `addWidget(statusBarWidget)`).
2. **Menu Bar**:
   - Under `Tools` (工具):
     - `System Status...` (Ctrl+Shift+M / Cmd+Shift+M) -> opens `SystemStatusPanel`
     - `Disk Usage Analyzer...` (Ctrl+Shift+D / Cmd+Shift+D) -> opens `DiskAnalyzePanel`
     - `Clean System...` -> opens `CleanPanel`
     - `Uninstall App...` -> opens `UninstallPanel`
3. **File Panel Context Menu (`src/atbcmder/ui/file_panel.py`)**:
   - For directories: Add menu action `"Analyze Disk Usage..."` -> launches `DiskAnalyzePanel` pre-targeted to selected path.

---

## 7. Implementation Sprints

### Sprint 1: Go Bridge Core & Build Setup
- Set up `mole-bridge/` Go project vendoring relevant code from tw93/Mole.
- Implement `status --json` and `analyze <path> --json`.
- Provide build script `scripts/build_mole_bridge.sh`.

### Sprint 2: Python Bridge & Toolbar Status Widgets
- Implement `schemas.py`, `bridge.py`, and `bridge_installer.py`.
- Build `StatusBarWidget` and `StatusPopup`.
- Integrate into `MainWindow` toolbar with real-time stream.

### Sprint 3: Disk Analyzer & File Panel Integration
- Implement `TreemapWidget` with squarified tile algorithm.
- Implement `DiskAnalyzePanel` with synchronized `QTreeView`.
- Hook directory context menu in `FilePanel`.

### Sprint 4: Clean & Uninstall Panels + Polish
- Implement `clean` and `uninstall` bridge wrappers and JSON protocol.
- Implement `CleanPanel` and `UninstallPanel` with dry-run safety gates.
- Internationalization (i18n) for all new UI strings in Chinese & English.
- End-to-end testing and verification.

---

## 8. Verification & Test Plan

1. **Automated Unit Tests**:
   - `tests/test_mole_bridge.py`: Mock `QProcess` stdout lines, verify signal dispatches.
   - `tests/test_mole_schemas.py`: Validate JSON deserialization edge cases (missing fields, unexpected types).
   - `tests/test_treemap.py`: Test treemap layout calculations, aspect ratio optimization, and empty inputs.
2. **Integration Checks**:
   - Run `./scripts/build_mole_bridge.sh` and verify executable size and startup time (< 50ms).
   - Validate `mole-bridge status --json` output against schema.
3. **Manual Verification**:
   - Verify memory and CPU footprint of ATBCmder with status polling running for > 15 minutes (no leak).
   - Test floating popup focus out dismiss behavior on macOS.
   - Test deep clean dry-run vs actual execution on dummy cache files.
