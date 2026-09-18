# Mole System Tools Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate macOS system maintenance, disk analysis, clean-up, and real-time monitoring capabilities from tw93/Mole into ATBCmder via a compiled Go bridge (`mole-bridge`) and PySide6 UI panels.

**Architecture:** A standalone Go CLI binary (`mole-bridge`) wraps tw93/Mole core logic and exports newline-delimited JSON or structured trees to stdout. A Python `MoleBridge` manager communicates via asynchronous `QProcess` streams, exposing Qt signals to a main toolbar mini-widget (`StatusBarWidget`), floating popup (`StatusPopup`), and dedicated tool panels (`SystemStatusPanel`, `DiskAnalyzePanel` with Treemap, `CleanPanel`, and `UninstallPanel`).

**Tech Stack:** Go 1.22+, Python 3.12+, PySide6 (Qt6), pytest, macOS APIs.

**Spec:** [docs/superpowers/specs/2026-09-17-mole-integration-design.md](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-09-17-mole-integration-design.md)

## Global Constraints

- **Python Floor**: Python 3.12+ with full type annotations.
- **Qt Toolkit**: PySide6 (Qt6 bindings), Fusion style with native macOS integrations.
- **Safety**: Destructive file operations must require dry-run verification and explicit confirmation.
- **Non-blocking UI**: All CLI and shell invocations must run via `QProcess` or background threads; never block the main Qt event loop.
- **i18n**: All user-facing strings must use `tr()` or `QCoreApplication.translate()`.
- **Packaging**: Default compiled binary path at `~/.local/share/atbcmder/bin/mole-bridge` or alongside application bundle.

---

### Task 1: Go Bridge Project Scaffolding & CLI Structure

**Files:**
- Create: `mole-bridge/go.mod`
- Create: `mole-bridge/main.go`
- Create: `mole-bridge/cmd/version.go`
- Test: `mole-bridge/main_test.go`

**Interfaces:**
- Consumes: Standard Go runtime & CLI flags.
- Produces: `mole-bridge version --json` returning `{"version": "1.0.0", "name": "mole-bridge"}`.

- [ ] **Step 1: Create go.mod and test for version command**

```go
// mole-bridge/main_test.go
package main

import (
	"bytes"
	"encoding/json"
	"os/exec"
	"testing"
)

func TestVersionCommandJSON(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "version", "--json")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run version command: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid json output: %v", err)
	}
	if res["name"] != "mole-bridge" {
		t.Errorf("expected name mole-bridge, got %v", res["name"])
	}
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd mole-bridge && go test -v`
Expected: FAIL (files missing)

- [ ] **Step 3: Implement main.go and version.go**

```go
// mole-bridge/go.mod
module github.com/aitobox/atbcmder/mole-bridge

go 1.22
```

```go
// mole-bridge/main.go
package main

import (
	"encoding/json"
	"fmt"
	"os"
)

const Version = "1.0.0"

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintf(os.Stderr, "Usage: mole-bridge <command> [options]\n")
		os.Exit(1)
	}

	cmd := os.Args[1]
	switch cmd {
	case "version":
		out := map[string]string{
			"name":    "mole-bridge",
			"version": Version,
		}
		data, _ := json.Marshal(out)
		fmt.Println(string(data))
	default:
		fmt.Fprintf(os.Stderr, "unknown command: %s\n", cmd)
		os.Exit(1)
	}
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd mole-bridge && go test -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mole-bridge/
git commit -m "feat(mole-bridge): scaffold Go bridge project and version command"
```

---

### Task 2: System Status & Disk Analyze JSON Subcommands in Go

**Files:**
- Create: `mole-bridge/cmd/status/metrics.go`
- Create: `mole-bridge/cmd/status/status.go`
- Create: `mole-bridge/cmd/analyze/analyze.go`
- Modify: `mole-bridge/main.go`
- Create: `scripts/build_mole_bridge.sh`
- Test: `mole-bridge/cmd/status/status_test.go`
- Test: `mole-bridge/cmd/analyze/analyze_test.go`

**Interfaces:**
- Consumes: macOS sysctl / vm_stat / df / top diagnostics.
- Produces:
  - `mole-bridge status --json` (streams JSON line per interval)
  - `mole-bridge analyze <path> --json` (outputs directory analysis tree)

- [ ] **Step 1: Write test for status and analyze commands**

```go
// mole-bridge/cmd/status/status_test.go
package status

import (
	"testing"
)

func TestCollectStatusSnapshot(t *testing.T) {
	snap := CollectSnapshot()
	if snap.Type != "status" {
		t.Errorf("expected type 'status', got %s", snap.Type)
	}
	if snap.CPU.Cores <= 0 {
		t.Errorf("expected CPU cores > 0, got %d", snap.CPU.Cores)
	}
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd mole-bridge && go test ./cmd/status -v`
Expected: FAIL (package undefined)

- [ ] **Step 3: Implement status collection and analyze logic**

Implement `CollectSnapshot()` reading CPU load, memory usage, disk mounts via system commands, and `AnalyzePath(path)` traversing directories and aggregating sizes. Wire into `main.go` for `mole-bridge status --json` and `mole-bridge analyze <path> --json`.

- [ ] **Step 4: Create build script `scripts/build_mole_bridge.sh`**

```bash
#!/usr/bin/env bash
set -e
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${HOME}/.local/share/atbcmder/bin"
mkdir -p "$BUILD_DIR"
cd "$ROOT_DIR/mole-bridge"
go build -ldflags="-s -w" -o "$BUILD_DIR/mole-bridge" .
echo "Built mole-bridge at $BUILD_DIR/mole-bridge"
```

- [ ] **Step 5: Run tests and build binary**

Run: `chmod +x scripts/build_mole_bridge.sh && ./scripts/build_mole_bridge.sh && cd mole-bridge && go test ./... -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add mole-bridge/ scripts/build_mole_bridge.sh
git commit -m "feat(mole-bridge): implement status and analyze JSON subcommands"
```

---

### Task 3: Python Dataclass Schemas (`src/atbcmder/core/mole/schemas.py`)

**Files:**
- Create: `src/atbcmder/core/mole/__init__.py`
- Create: `src/atbcmder/core/mole/schemas.py`
- Test: `tests/test_mole_schemas.py`

**Interfaces:**
- Consumes: Raw JSON dictionaries parsed from `mole-bridge` stdout.
- Produces: Strongly typed Python dataclasses: `StatusSnapshot`, `AnalyzeTree`, `AnalyzeNode`, `CleanCategory`, `AppInfo`.

- [ ] **Step 1: Write failing schema tests**

```python
# tests/test_mole_schemas.py
from atbcmder.core.mole.schemas import StatusSnapshot, AnalyzeTree, CleanCategory

def test_status_snapshot_deserialization():
    data = {
        "type": "status",
        "ts": 1726574170,
        "cpu": {"usage": 12.3, "cores": 10, "model": "Apple M3"},
        "memory": {"used_gb": 14.2, "total_gb": 18.0, "pressure": "nominal"},
        "disk": [{"mount": "/", "used_gb": 312.4, "total_gb": 994.6}],
        "network": {"rx_bps": 1024000, "tx_bps": 512000, "interface": "en0"},
        "gpu": {"usage": 5.0, "model": "Apple M3"},
        "battery": {"pct": 82, "charging": False, "health": "normal"},
        "top_processes": [{"pid": 1, "name": "launchd", "cpu_pct": 0.1, "mem_mb": 15.0}]
    }
    snap = StatusSnapshot.from_json(data)
    assert snap.cpu.usage == 12.3
    assert snap.memory.total_gb == 18.0
    assert len(snap.disk) == 1
    assert snap.top_processes[0].name == "launchd"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_mole_schemas.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `schemas.py`**

Define dataclasses `CpuInfo`, `MemInfo`, `DiskInfo`, `NetworkInfo`, `GpuInfo`, `BatteryInfo`, `ProcessInfo`, `StatusSnapshot`, `AnalyzeNode`, `AnalyzeTree`, `CleanCategory`, and `AppInfo` with safe `.from_json(dict)` methods handling missing or null fields gracefully.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_mole_schemas.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/mole/ tests/test_mole_schemas.py
git commit -m "feat(mole): add type-safe schemas for mole bridge communication"
```

---

### Task 4: Python `MoleBridge` QProcess Controller & Installer

**Files:**
- Create: `src/atbcmder/core/mole/bridge.py`
- Create: `src/atbcmder/core/mole/bridge_installer.py`
- Test: `tests/test_mole_bridge.py`

**Interfaces:**
- Consumes: `mole-bridge` binary via `QProcess`.
- Produces: Qt signals: `status_updated(StatusSnapshot)`, `analyze_ready(AnalyzeTree)`, `error_occurred(str)`, `bridge_unavailable(str)`.

- [ ] **Step 1: Write mock QProcess test for `MoleBridge`**

```python
# tests/test_mole_bridge.py
from PySide6.QtCore import QCoreApplication
from atbcmder.core.mole.bridge import MoleBridge
from atbcmder.core.mole.schemas import StatusSnapshot

def test_mole_bridge_process_line_emits_signal(qapp):
    bridge = MoleBridge()
    received = []
    bridge.status_updated.connect(lambda s: received.append(s))
    
    line = '{"type":"status","ts":100,"cpu":{"usage":20.0,"cores":8,"model":"M1"},"memory":{"used_gb":8.0,"total_gb":16.0,"pressure":"normal"},"disk":[],"network":{"rx_bps":0,"tx_bps":0,"interface":"en0"},"gpu":null,"battery":null,"top_processes":[]}'
    bridge._handle_status_line(line)
    
    assert len(received) == 1
    assert received[0].cpu.usage == 20.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_mole_bridge.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `bridge.py` and `bridge_installer.py`**

Implement `MoleBridge(QObject)` with `start_status_watch()`, `stop_status_watch()`, `run_analyze(path)`, line buffer parser, crash recovery (up to 3 retries), and `MoleBridgeInstaller.ensure_available()` to locate or build the binary.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_mole_bridge.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/mole/ tests/test_mole_bridge.py
git commit -m "feat(mole): implement MoleBridge QProcess wrapper and bridge installer"
```

---

### Task 5: Main Toolbar `StatusBarWidget` & Floating `StatusPopup`

**Files:**
- Create: `src/atbcmder/ui/system_tools/__init__.py`
- Create: `src/atbcmder/ui/system_tools/status_bar_widget.py`
- Create: `src/atbcmder/ui/system_tools/status_popup.py`
- Test: `tests/test_status_bar_widget.py`

**Interfaces:**
- Consumes: `MoleBridge.status_updated(StatusSnapshot)`.
- Produces:
  - `StatusBarWidget`: QWidget in toolbar displaying mini CPU/MEM gauges and network rate.
  - `StatusPopup`: Frameless floating window appearing on click, auto-dismissing on focus lost.

- [ ] **Step 1: Write UI widget test**

```python
# tests/test_status_bar_widget.py
from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
from atbcmder.core.mole.schemas import StatusSnapshot, CpuInfo, MemInfo, NetworkInfo

def test_status_bar_widget_update(qapp):
    widget = StatusBarWidget()
    snap = StatusSnapshot(
        ts=1,
        cpu=CpuInfo(usage=45.0, cores=8, model="M1"),
        memory=MemInfo(used_gb=10.0, total_gb=16.0, pressure="nominal"),
        disk=[],
        network=NetworkInfo(rx_bps=1048576, tx_bps=524288, interface="en0"),
        gpu=None, battery=None, top_processes=[]
    )
    widget.update_status(snap)
    assert "45%" in widget.cpu_label.text()
    assert "62%" in widget.mem_label.text()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_status_bar_widget.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `StatusBarWidget` and `StatusPopup`**

Implement styled mini progress bars with adaptive threshold coloring (Green < 75%, Orange 75-90%, Red > 90%). Implement `StatusPopup` with `Qt.Tool | Qt.FramelessWindowHint` and top processes listing.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_status_bar_widget.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/system_tools/ tests/test_status_bar_widget.py
git commit -m "feat(ui): add StatusBarWidget and StatusPopup components"
```

---

### Task 6: MainWindow Integration for Live Status & Full `SystemStatusPanel`

**Files:**
- Create: `src/atbcmder/ui/system_tools/system_status_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_system_status_panel.py`

**Interfaces:**
- Consumes: `StatusBarWidget`, `SystemStatusPanel`, `MoleBridge`.
- Produces: Integrated top toolbar right widget, `Tools -> System Status...` menu action.

- [ ] **Step 1: Write integration test verifying menu and toolbar attachment**

```python
# tests/test_system_status_panel.py
from atbcmder.ui.main_window import MainWindow

def test_main_window_has_status_widget(qapp, monkeypatch):
    # Verify status bar widget is mounted on toolbar
    window = MainWindow()
    assert hasattr(window, "status_bar_widget")
    assert window.status_bar_widget is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_system_status_panel.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `SystemStatusPanel` and wire `MainWindow`**

Mount `StatusBarWidget` to the right side of `main_window.py` toolbar. Add menu action in `Tools` to open `SystemStatusPanel`. Start `MoleBridge` status watch when window loads.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_system_status_panel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py src/atbcmder/ui/system_tools/system_status_panel.py tests/test_system_status_panel.py
git commit -m "feat(ui): integrate status bar widget into main window toolbar and add full system panel"
```

---

### Task 7: Disk Analyzer Squarified `TreemapWidget`

**Files:**
- Create: `src/atbcmder/ui/system_tools/treemap_widget.py`
- Test: `tests/test_treemap.py`

**Interfaces:**
- Consumes: Hierarchical node list with size values.
- Produces: `TreemapWidget(QWidget)` with squarified rectangle layout and click event emitting selected path.

- [ ] **Step 1: Write test for treemap squarified calculation**

```python
# tests/test_treemap.py
from atbcmder.ui.system_tools.treemap_widget import compute_squarified_layout, TreemapItem

def test_squarified_layout_bounds():
    items = [
        TreemapItem("A", 60),
        TreemapItem("B", 30),
        TreemapItem("C", 10),
    ]
    rects = compute_squarified_layout(items, width=100, height=100)
    assert len(rects) == 3
    # Ensure all rectangles fit inside container bounds
    for item, r in rects:
        assert 0 <= r.x() and r.right() <= 101
        assert 0 <= r.y() and r.bottom() <= 101
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_treemap.py -v`
Expected: FAIL

- [ ] **Step 3: Implement squarified algorithm and `TreemapWidget`**

Implement standard squarified treemap calculation minimizing aspect ratios. Render colored blocks with labels and tooltips in `paintEvent`. Emit `node_selected(str)` on click.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_treemap.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/system_tools/treemap_widget.py tests/test_treemap.py
git commit -m "feat(ui): implement squarified TreemapWidget for disk visualization"
```

---

### Task 8: `DiskAnalyzePanel` & File Panel Context Menu Hook

**Files:**
- Create: `src/atbcmder/ui/system_tools/disk_analyze_panel.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_disk_analyze_panel.py`

**Interfaces:**
- Consumes: `MoleBridge.run_analyze(path)`, `TreemapWidget`.
- Produces: Synchronized tree and treemap visualization dialog; `"Analyze Disk Usage..."` context menu option for folders.

- [ ] **Step 1: Write dialog initialization and data binding test**

```python
# tests/test_disk_analyze_panel.py
from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
from atbcmder.core.mole.schemas import AnalyzeTree, AnalyzeNode

def test_disk_analyze_panel_populate(qapp):
    panel = DiskAnalyzePanel(target_path="/tmp")
    tree = AnalyzeTree(
        root="/tmp",
        total_bytes=1000,
        nodes=[AnalyzeNode(path="a.txt", bytes=600, children=[], is_file=True)],
        insights=["Top folder: a.txt"]
    )
    panel.set_tree_data(tree)
    assert panel.tree_view.model().rowCount() == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_disk_analyze_panel.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `DiskAnalyzePanel` and context menu hook**

Build split layout (left: `QTreeView`, right: `TreemapWidget`). Connect selection signal between tree and treemap. In `file_panel.py`, add context menu item on directory items opening `DiskAnalyzePanel(path)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_disk_analyze_panel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/system_tools/disk_analyze_panel.py src/atbcmder/ui/file_panel.py tests/test_disk_analyze_panel.py
git commit -m "feat(ui): implement DiskAnalyzePanel and hook into file panel context menu"
```

---

### Task 9: Two-Stage System `CleanPanel`

**Files:**
- Modify: `mole-bridge/main.go`
- Create: `mole-bridge/cmd/clean/clean.go`
- Create: `src/atbcmder/ui/system_tools/clean_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_clean_panel.py`

**Interfaces:**
- Consumes: `mole-bridge clean --dry-run` and `mole-bridge clean --execute`.
- Produces: Safe cleaning modal dialog with category checkboxes, dry-run scan results, progress bar, and summary.

- [ ] **Step 1: Write test for CleanPanel two-stage workflow**

```python
# tests/test_clean_panel.py
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.core.mole.schemas import CleanCategory

def test_clean_panel_scan_results(qapp):
    panel = CleanPanel()
    categories = [
        CleanCategory(id="caches", name="App Caches", risk="safe", items=10, size_bytes=1048576, paths=[])
    ]
    panel.load_scan_results(categories)
    assert panel.execute_button.isEnabled() is True
    assert panel.total_size_label.text() != ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_clean_panel.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `clean` command in Go and `CleanPanel` in PySide6**

In `mole-bridge`, implement scanner identifying caches, trash, and logs, emitting categories in JSON. In `CleanPanel`, enforce mandatory scan before execute button unlocks. Show progress feedback and cumulative reclaimed storage.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_clean_panel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mole-bridge/ src/atbcmder/ui/system_tools/clean_panel.py tests/test_clean_panel.py
git commit -m "feat(ui): implement two-stage safe CleanPanel and clean CLI command"
```

---

### Task 10: App `UninstallPanel` with Remnant Discovery

**Files:**
- Modify: `mole-bridge/main.go`
- Create: `mole-bridge/cmd/uninstall/uninstall.go`
- Create: `src/atbcmder/ui/system_tools/uninstall_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_uninstall_panel.py`

**Interfaces:**
- Consumes: `mole-bridge uninstall --list`, `--dry-run <app>`, and `--execute <app>`.
- Produces: Searchable installed application manager with orphan leftover detection and removal.

- [ ] **Step 1: Write test for UninstallPanel app list population**

```python
# tests/test_uninstall_panel.py
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel
from atbcmder.core.mole.schemas import AppInfo

def test_uninstall_panel_load_apps(qapp):
    panel = UninstallPanel()
    apps = [
        AppInfo(name="DemoApp", bundle_id="com.example.demo", version="1.0", size_bytes=10000000)
    ]
    panel.populate_apps(apps)
    assert panel.app_table.model().rowCount() == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_uninstall_panel.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `uninstall` in Go and `UninstallPanel` in PySide6**

Scan `/Applications` and `~/Applications` with CFBundle identifier resolution. Find matching files in `~/Library/Preferences`, `~/Library/Caches`, and `~/Library/Application Support`. Display remnant breakdown with strict confirmation prompt.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_uninstall_panel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mole-bridge/ src/atbcmder/ui/system_tools/uninstall_panel.py tests/test_uninstall_panel.py
git commit -m "feat(ui): implement UninstallPanel with remnant detection"
```

---

### Task 11: Internationalization (i18n), Verification & End-to-End Testing

**Files:**
- Modify: `src/atbcmder/locale/zh_CN.po`
- Modify: `src/atbcmder/locale/en_US.po`
- Test: `tests/test_mole_integration_e2e.py`

**Interfaces:**
- Consumes: All Mole integration components.
- Produces: Complete Chinese & English translations, full regression test suite.

- [ ] **Step 1: Write E2E integration test**

```python
# tests/test_mole_integration_e2e.py
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.mole.bridge import MoleBridge

def test_e2e_mole_subsystem_initialization(qapp):
    window = MainWindow()
    bridge = MoleBridge.instance()
    assert bridge is not None
    assert window.status_bar_widget is not None
```

- [ ] **Step 2: Run test suite**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_mole_*.py tests/test_status_*.py -v`
Expected: PASS

- [ ] **Step 3: Update locale files with Chinese and English strings**

Translate all labels, tooltips, dialog prompts, and error messages in `zh_CN.po` and compile catalogs.

- [ ] **Step 4: Verify full test suite passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/ -v`
Expected: All tests pass.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/locale/ tests/test_mole_integration_e2e.py
git commit -m "feat(i18n): finalize localization and e2e integration tests for Mole tools"
```

---

### Task 12: Operations Audit Logging (`operations.log`)

**Files:**
- Create: `src/atbcmder/core/mole/audit.py`
- Modify: `src/atbcmder/core/mole/bridge.py`
- Test: `tests/test_mole_audit.py`

**Requirements:**
- Store operation audit entries in ATBCmder log directory (`actual_log_path().parent / "operations.log"`).
- Record structured audit entries for Clean (timestamp, category, items deleted, reclaimed bytes, target paths).
- Record structured audit entries for Uninstall (timestamp, app name, bundle ID, app path, remnants count, reclaimed bytes, remnants_only flag).
- Provide safe asynchronous or thread-safe logging.

---

### Task 13: StatusBarWidget Context Menu & Customization

**Files:**
- Modify: `src/atbcmder/ui/system_tools/status_bar_widget.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_status_bar_widget.py`

**Requirements:**
- Add right-click context menu on `StatusBarWidget`:
  - Pause / Resume Monitoring (toggles status watch).
  - Refresh Interval submenu (1s, 2s, 5s).
  - Hide System Monitor (hides the widget from toolbar; configurable/reversible via menu).
- Persist user preference for refresh interval.

---

### Task 14: SystemStatusPanel Process Management ("Kill Process")

**Files:**
- Modify: `src/atbcmder/ui/system_tools/system_status_panel.py`
- Test: `tests/test_system_status_panel.py`

**Requirements:**
- Add right-click context menu on `process_table` in `SystemStatusPanel`:
  - Terminate Process (SIGTERM via `os.kill(pid, signal.SIGTERM)`).
  - Force Kill Process (SIGKILL via `os.kill(pid, signal.SIGKILL)`).
- Confirmation dialog displaying process name and PID.
- Handle permission errors gracefully.

---

### Task 15: DiskAnalyzePanel Report Export (CSV/TXT)

**Files:**
- Modify: `src/atbcmder/ui/system_tools/disk_analyze_panel.py`
- Test: `tests/test_disk_analyze_panel.py`

**Requirements:**
- Add "Export Report..." button and menu item in `DiskAnalyzePanel`.
- Export options: CSV (`Path,Type,Size (Bytes),Human Size,Percentage`) and formatted text summary.
- Standard file save dialog with default filename based on scanned path and timestamp.

---

### Task 16: Extended Clean Categories (Docker, Homebrew, CocoaPods)

**Files:**
- Modify: `mole-bridge/cmd/clean/clean.go`
- Modify: `mole-bridge/cmd/clean/clean_test.go`
- Modify: `src/atbcmder/core/mole/schemas.py`
- Modify: `src/atbcmder/ui/system_tools/clean_panel.py`
- Test: `tests/test_clean_panel.py`

**Requirements:**
- Add scanning and cleaning for:
  - Homebrew download cache (`~/Library/Caches/Homebrew`).
  - CocoaPods cache (`~/Library/Caches/CocoaPods`).
  - Docker builder and image cache (`docker system df` / `docker builder prune -f` if docker is running, or container caches).
- Expose new categories in Go CLI `--json` and Python UI with appropriate risk levels.

---

### Task 17: Universal Binary Build Script & App Bundle Packaging

**Files:**
- Create: `scripts/build_mole_bridge_universal.sh`
- Modify: `src/atbcmder/core/mole/bridge_installer.py`
- Test: `tests/test_mole_bridge.py`

**Requirements:**
- `scripts/build_mole_bridge_universal.sh` compiles for both `darwin/arm64` and `darwin/amd64`, then packages with `lipo -create` into a single universal binary.
- `MoleBridgeInstaller` prioritizes `Contents/Resources/bin/mole-bridge` inside `.app` bundles, allowing pre-bundled distribution.

