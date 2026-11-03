# Spec: Issue #102 — Sandbox Running Applications View for System Status Panel

**Date:** 2026-11-02  
**Branch:** `agent/issue-102-sandbox-running-apps`  
**Issue:** [#102](https://github.com/aitobox/ATBCmder/issues/102)  

---

## Problem Statement

In the App Store sandbox environment, `SystemStatusPanel._build_ui()` unconditionally hides the entire `proc_section` groupbox because:
- `/bin/ps` (SUID) is blocked by sandbox kernel policy
- POSIX `os.kill()` to non-child processes violates App Store Guideline 2.4.5

This leaves blank space at the bottom of the panel and eliminates all process-level visibility for sandboxed users.

---

## Goal

Replace the hidden `proc_section` with a **Running Applications card** in sandbox mode, powered entirely by `NSWorkspace.sharedWorkspace().runningApplications()` — a fully sandbox-compliant macOS API. Non-sandbox mode is unchanged.

---

## Design

### Dual-Mode Architecture

```
SystemStatusPanel._build_ui()
    └── if is_sandboxed():
            self.apps_section = self._create_running_apps_card()   # NEW
            main_layout.addWidget(self.apps_section, 1)
        else:
            self.proc_section = self._create_processes_card()       # EXISTING
            main_layout.addWidget(self.proc_section, 1)
```

### New Component: `RunningAppsWorker` (QThread)

A background QThread that polls `NSWorkspace.sharedWorkspace().runningApplications()` every 3 seconds. Emits `apps_updated(list[RunningAppInfo])` signal. Falls back gracefully if PyObjC is unavailable (e.g., non-Darwin or missing import).

```python
@dataclass
class RunningAppInfo:
    name: str          # app.localizedName()
    pid: int           # app.processIdentifier()
    bundle_id: str     # app.bundleIdentifier() or ""
    status: str        # "Active" | "Background" | "Accessory"
    icon_path: str     # app.bundleURL().path() for icon extraction, or ""
    launch_date: str   # formatted launch time or ""
```

### New Method: `_create_running_apps_card()` → `QGroupBox`

Builds the sandbox-mode process card with:
- **GroupBox title**: "Running Applications" (i18n)
- **Search bar**: same `QLineEdit` pattern as existing proc card  
- **QTableWidget** with columns: Icon | Name | PID | Status | Launch Time | Bundle ID
  - Icon column: 24×24 `QLabel` with app icon extracted via PyObjC `NSImage → QImage`
  - Sortable (name/pid)
  - Context menu: Quit / Force Quit / Bring to Front / Reveal in Finder
- **Refresh timer**: `QTimer` (3 s) or direct `RunningAppsWorker` signal

### Context Menu (Sandbox-Compliant)

```
┌─────────────────────────────────────┐
│  Quit [AppName]                     │  → app.terminate()
│  Force Quit [AppName]               │  → app.forceTerminate()
│  ─────────────────────────────────  │
│  Bring to Front                     │  → app.activateWithOptions_(0)
│  Reveal in Finder                   │  → subprocess open bundleURL
└─────────────────────────────────────┘
```

No POSIX signal calls anywhere in this path.

### Sandbox Environment Determination

Re-uses existing `atbcmder.platform.macos_sandbox.is_sandboxed()` (no change needed).

---

## Data Flow

```
RunningAppsWorker (QThread, 3s poll)
    │  NSWorkspace.runningApplications()
    │  → list[RunningAppInfo]
    ▼
apps_updated signal
    │
SystemStatusPanel.slot_apps_updated()
    │
_populate_running_apps_table()
    └── update QTableWidget rows (preserve sort/scroll position)
```

---

## i18n Strings Required (all new)

| Source string | Notes |
|---|---|
| `"Running Applications"` | GroupBox title |
| `"Search by name, PID, or bundle ID…"` | Search placeholder |
| `"Name"` | Column header |
| `"PID"` | Column header (reused) |
| `"Status"` | Column header |
| `"Launch Time"` | Column header |
| `"Bundle ID"` | Column header |
| `"Active"` | Status badge |
| `"Background"` | Status badge |
| `"Accessory"` | Status badge |
| `"Quit %1"` | Context menu action |
| `"Force Quit %1"` | Context menu action |
| `"Bring to Front"` | Context menu action |
| `"Reveal in Finder"` | Context menu action |
| `"Quit application '%1'?"` | Confirm dialog |
| `"Force quit '%1'?"` | Confirm dialog |
| `"Failed to quit '%1': %2"` | Error message |

All 31 language `.po` files must receive translations for the above strings.

---

## Files Affected

| File | Change |
|---|---|
| `src/atbcmder/ui/system_tools/system_status_panel.py` | Add `RunningAppsWorker`, `RunningAppInfo`, `_create_running_apps_card()`, `slot_apps_updated()`, `_populate_running_apps_table()`, context menu handler; update `_build_ui()` for sandbox branch; update `retranslate_ui()` |
| `src/atbcmder/locale/atbcmder.pot` | Add new msgid entries |
| `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po` | Add translations for all 31 languages |
| `tests/test_system_status_panel.py` | Add sandbox-mode tests for new card |

---

## Edge Cases

1. **PyObjC not available** (non-Darwin, test environment): Worker detects import error and emits `apps_updated([])` — table shows empty state with explanatory label.
2. **App quits between poll and action**: `app.terminate()` may fail silently; catch `Exception` and log.
3. **Thousands of apps** (unlikely but >100): Table uses `setUpdatesEnabled(False/True)` guards for batch row updates.
4. **App with no icon**: Show generic file icon via `QStyle.StandardPixmap.SP_FileIcon`.
5. **App with no launch date**: Show `"—"` (em dash).
6. **Search filter**: Applied client-side (row hide/show) after each poll update.
7. **Language switch**: `retranslate_ui()` updates GroupBox title, column headers, search placeholder.
8. **Panel closed while worker running**: Worker is stopped (`quit()/wait()`) in `_cleanup_on_close()`.
9. **`activate_with_options_` raises**: Catch and log; do not crash.

---

## Non-Sandbox Mode

Zero changes to existing `_create_processes_card()`, `update_status()` process table rendering, or any POSIX kill paths. The non-sandbox code path is completely unmodified.

---

## Acceptance Criteria

- [ ] Sandbox mode shows "Running Applications" card at panel bottom (no blank space)
- [ ] Card lists all running GUI apps with name, PID, status, launch time, bundle ID
- [ ] App icons shown (24×24, Retina-quality where available)
- [ ] Right-click Quit/Force Quit uses `NSRunningApplication` methods only (no POSIX signals)
- [ ] Right-click Bring to Front and Reveal in Finder work
- [ ] Search filter works by name/PID/bundle ID
- [ ] Non-sandbox mode is identical to current behavior
- [ ] All UI strings wrapped in `tr()`, translated for all 31 languages
- [ ] `retranslate_ui()` updates sandbox card strings
- [ ] Tests pass for both sandbox and non-sandbox branch
- [ ] Worker thread stops cleanly on panel close
