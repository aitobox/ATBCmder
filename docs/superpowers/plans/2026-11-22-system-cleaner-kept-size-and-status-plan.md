# System Cleaner Kept-Item Size & Status Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or subagent-driven-development) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure real or bounded-approximate sizes for kept items in System Cleaner, split vague `"protected"` reasons into accurate codes, eliminate Edge/Chrome wildcard symlink false positives, render Display Option 1 with default Size-descending tiered sorting, and translate all new UI strings across 31 locales while preserving all deletion safety boundaries.

**Architecture:** Reuse already-collected `safety.Snapshot` nodes or run a bounded non-symlink-following read-only walk (`1.5s` / `200,000` nodes) in Go (`atbsys`) for kept items, emitting optional `size_approximate` alongside granular `reason_code` values without ever inserting kept items into `plan.Candidates`. Render kept sizes and mixed-group summaries in PySide6 (`ApplicationCleanView` + `CleanPanel`) using a custom `_CleanSortProxyModel` defaulting to Size descending, and synchronize 14 new UI strings across all 31 `.po`/`.mo` catalogs.

**Tech Stack:** Go 1.26.10 (`atbsys` CLI), Python 3.12+ / PySide6 (Qt6), pytest, ruff, gettext `.po`/`.mo`.

**Spec:** [2026-11-22-system-cleaner-kept-size-and-status-design.md](../specs/2026-11-22-system-cleaner-kept-size-and-status-design.md)

## Global Constraints
- `eligibility == "kept"` items NEVER enter `plan.Candidates`, NEVER become `Selected = true`, and NEVER contribute to `CleanScanResult.TotalBytes`, `CleanCategory.SizeBytes`, or `Total Reclaimable`.
- Never follow symlinks when measuring kept paths (`safety.ValidateNoLinks` + `os.Lstat` + `filepath.WalkDir`).
- Keep `item.Allocations` empty on all kept items.
- Backward-compatible protocol v2 (`size_approximate` optional bool defaulting to `false`).
- 100% UI string coverage via `tr()` + all 31 `.po`/`.mo` catalogs compiled.

## Review Focus
- **Kept size leaking into totals or deletion confirmation**: verified by Go `TotalBytes` checks and PySide6 `total_size_label` / `selected_bytes()` tests with mixed ready + large kept items.
- **Symlink traversal / ancestor symlink bypass**: verified by Go tests with inner symlink pointing to a huge external file and symlinked ancestor directory.
- **In-scan `"changed"` or plan-limit (`>= 512`) demotion leaving stale `Allocations`**: verified by checking demoted kept items clear `Allocations` and stay excluded from `plan.Candidates`.
- **Execution failure (`_failed_reasons`) vs ordinary `kept` items and post-cleanup `retranslate_ui()`**: verified by checking `retranslate_ui()` preserves `"Cleanup complete!"` after execution and failed items aren't summarized as `"Kept"`.
- **Wildcard symlink skipping vs fixed-leaf symlink protection**: verified by `applicationCandidates` test with `Microsoft Edge/SingletonLock` skipped while `Code/Cache` symlink still reports `contains_symlink`.

---

### Task 1: Go Engine — Kept Size Measurement, Reason Codes & Wildcard Symlink Fix

**Files:**
- Modify: `src/atbsys-bridge/cmd/clean/app_scan.go`
- Modify: `src/atbsys-bridge/cmd/clean/app_rules.go`
- Test: `src/atbsys-bridge/cmd/clean/clean_test.go`

**Interfaces:**
- Produces: `CleanItem.SizeApproximate` (`json:"size_approximate,omitempty"`), refined `reason_code` set (`contains_database`, `in_use`, `handle_unknown`, `contains_symlink`, `too_many_files`, `unwritable`), and wildcard symlink skipping in `applicationCandidates`.

- [ ] **Step 1: Write failing tests in `src/atbsys-bridge/cmd/clean/clean_test.go`**
  Cover: `Cache.db` → `contains_database` with `SizeKnown=true`, `!SizeApproximate`, excluded from `TotalBytes`; `handles` returning `"active"`/`"unknown"` → `in_use`/`handle_unknown` with known size; inner symlink → `contains_symlink` with known size excluding external target; unwritable subdir → `unwritable`, `SizeKnown=true`, `ScanStatus=="complete"`; `app_running` + `chmod 000` child dir → `SizeKnown=true`, `SizeApproximate=true`; node-limit truncation via injectable vars (`keptMeasureMaxNodes`, `keptMeasureTimeout`); full `cleanupReason` table test; `applicationCandidates` skipping `Microsoft Edge/SingletonLock` symlink while flagging fixed symlink leaf `Code/Cache` as `contains_symlink`.
- [ ] **Step 2: Run Go tests to confirm failure**
  Run: `cd src/atbsys-bridge && go test ./cmd/clean/...` (Expected: FAIL).
- [ ] **Step 3: Implement Go changes in `app_scan.go` and `app_rules.go`**
  - Add `SizeApproximate bool` to `CleanItem`, `measureKeptItem(ctx, *CleanItem, *safety.Snapshot)`, injectable `keptMeasureMaxNodes = 200000` and `keptMeasureTimeout = 1500 * time.Millisecond`.
  - Call `measureKeptItem` in `check()` failure branch and `"changed"` branch; clear `item.Allocations` on `"changed"` and plan-limit kept demotions.
  - Update `cleanupReason` and `ScanStatus = "partial"` triggers (`scan_incomplete`, `too_many_files`, `unavailable`).
  - Add `viaWildcard bool` to `walk` in `applicationCandidates` and rename fixed-leaf symlink issue to `"contains_symlink"`.
- [ ] **Step 4: Run Go test suite & vet**
  Run: `cd src/atbsys-bridge && go test -race ./... && go vet ./...` (Expected: PASS).
- [ ] **Step 5: Commit Go changes**

---

### Task 2: Python Schema Extension

**Files:**
- Modify: `src/atbcmder/core/atbsys/schemas.py`
- Test: `tests/test_atbsys_schemas.py`

**Interfaces:**
- Consumes: JSON `size_approximate` boolean from `atbsys`.
- Produces: `CleanItem.size_approximate: bool = False`.

- [ ] **Step 1: Write failing schema test in `tests/test_atbsys_schemas.py`**
  Verify `CleanItem.from_json` defaults `size_approximate` to `False` when omitted and round-trips `True` via `to_dict()`.
- [ ] **Step 2: Run pytest to verify failure**
  Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_atbsys_schemas.py -v`.
- [ ] **Step 3: Update `CleanItem` in `src/atbcmder/core/atbsys/schemas.py`**
- [ ] **Step 4: Re-run schema tests and verify PASS**

---

### Task 3: UI Display Option 1, Tiered Size-Descending Sort & Scan Status

**Files:**
- Modify: `src/atbcmder/ui/system_tools/application_clean_view.py`
- Modify: `src/atbcmder/ui/system_tools/clean_panel.py`
- Test: `tests/test_clean_panel.py`

**Interfaces:**
- Consumes: `CleanItem.size_approximate`, refined `reason_code`, `CleanScanResult.scan_status`.
- Produces: `_CleanSortProxyModel` defaulting to column 1 descending, Display Option 1 rendering, itemized partial scan status label, and 14 new `tr()` strings.

- [ ] **Step 1: Write failing UI tests in `tests/test_clean_panel.py`**
  Cover: Display Option 1 mixed & pure-kept groups (`+%1 kept`, greyed rows, tooltips), approximate leaf `≥` prefix, default sort indicator `(1, DescendingOrder)` with reclaimable > kept > Unknown ordering, `total_size_label` / `selected_bytes()` excluding kept items, partial scan count in `step_label`, `retranslate_ui()` preserving `"Cleanup complete!"` while refreshing scan-complete text, and all new `reason_text()` codes.
- [ ] **Step 2: Run UI tests to verify failure**
  Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_clean_panel.py -v`.
- [ ] **Step 3: Implement `application_clean_view.py` and `clean_panel.py` per Spec §5.3**
- [ ] **Step 4: Run targeted Python tests + `ruff check src`**
  Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_clean_panel.py tests/test_atbsys_schemas.py tests/test_atbsys_bridge.py tests/codereview/20261025_app_cleaning/ tests/codereview/20261024_133805/ -q` and `conda run -n ATBCmder ruff check src`.
- [ ] **Step 5: Commit schema + UI changes**

---

### Task 4: 31-Language i18n Synchronization & Compilation

**Files:**
- Create: `scripts/translations_cleaner_kept_sizes.py`
- Modify: `src/atbcmder/locale/atbcmder.pot` and all 31 `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.{po,mo}`
- Test: `tests/test_clean_panel.py`

- [ ] **Step 1: Sync `.pot` and catalogs**
  Run: `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`
- [ ] **Step 2: Create `scripts/translations_cleaner_kept_sizes.py` with idiomatic translations for all 14 strings across all 31 locales and run it**
- [ ] **Step 3: Add catalog completeness test to `tests/test_clean_panel.py` and run it**
- [ ] **Step 4: Commit i18n updates**

---

### Task 5: Build Helper, Full Verification, Real-Machine Check & PR

- [ ] **Step 1: Rebuild `atbsys` via `./scripts/build_atbsys.sh`**
- [ ] **Step 2: Run full test suite & read-only real-machine `atbsys clean --dry-run --json` sanity check**
- [ ] **Step 3: Push branch `feat/cleaner-kept-size-status` and open PR against `main`**
