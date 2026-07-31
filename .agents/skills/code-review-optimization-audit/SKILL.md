---
name: code-review-optimization-audit
description: Use when conducting a comprehensive codebase review, formulating prioritized optimization or bugfix plans, and executing fixes in structured batches for ATBCmder
---

# Code Review & Optimization Audit

## Overview
A structured 4-phase workflow for performing thorough code reviews, categorizing technical debt and bugs into 4 distinct risk categories, presenting detailed implementation plans, and executing phased fixes with automated test verification for ATBCmder.

## Triggering Conditions
Use when:
- The user requests a comprehensive code review, code quality audit, or performance review
- The user asks to find bugs, security risks, concurrency issues, memory leaks, or architectural problems
- The user asks to check i18n completeness, hardcoded UI strings, or localized text formatting
- The user asks for a phased "review -> plan -> execute" workflow across the ATBCmder codebase

---

## 4-Phase Audit & Fix Workflow

```
[Phase 1: Multi-Agent Code Review & i18n Audit]
       │
       ▼
[Phase 2: Categorized Implementation Plan]
       │
       ▼
[Phase 3: Phased Batch Execution & Testing]
       │
       ▼
[Phase 4: Walkthrough & Git Merge Verification]
```

### Phase 1: Code Review & Problem Inventory
1. **Parallel Inspection**: Dispatch subagents (or inspect code modules directly) across core domains:
   - UI & View Models (`ui/main_window.py`, `ui/file_panel.py`, `core/fs_model.py`)
   - Concurrency & Threading (`core/file_ops.py`, `core/transfer_queue.py`, `vfs/network_transfer.py`)
   - VFS Protocols (`vfs/ftp_vfs.py`, `sftp_vfs.py`, `webdav_vfs.py`, `samba_mounter.py`)
   - Core Services & Security (`core/config.py`, `core/elevation.py`, `core/differ.py`)
   - **i18n & Localization Audit**: Inspect all newly added or modified UI text, dialog titles, error messages, and status indicators:
     - Verify every user-facing string is wrapped in `tr(...)` or `self.tr(...)` from `atbcmder.core.i18n`.
     - Check that translated format strings with placeholders (`%s`, `%d`) use safe `try...except (TypeError, ValueError)` fallbacks to prevent localized runtime crashes.
     - Audit for hardcoded English/Chinese text literals bypassing the translation layer.
2. **Strict Inventory Rules**: Do **NOT** modify any source code during Phase 1.
3. **Problem Classification**: Group identified issues into 4 standardized categories:
   - **Category 1**: Critical Bugs, Security Risks & i18n/Data Integrity (Command injections, plain-text credential leaks, untranslated/broken i18n format strings, data loss, OOM crashes).
   - **Category 2**: Concurrency, Threading & Memory Leaks (Missing mutex protection on queues, QThread/QDialog leaks, socket leaks, thread-safety).
   - **Category 3**: Performance Optimizations (Syscall I/O buffer sizes, $O(N)$ vs $O(1)$ hotkey lookups, pre-compiled filter pattern matching).
   - **Category 4**: Code Architecture & Organization (Monolithic file refactoring, unified VFS exceptions, base class extraction).

---

### Phase 2: Categorized Implementation Plan
1. **Create Artifact**: Write an `implementation_plan.md` artifact detailing proposed fixes per category.
2. **Include Open Questions & Alerts**: Highlight breaking changes or architectural decisions using GitHub alerts (`> [!IMPORTANT]`, `> [!WARNING]`).
3. **User Alignment**: Present the plan to the user for phased approval (e.g. Category 1 first, then Category 2, 3, 4).

---

### Phase 3: Phased Batch Execution & Verification
1. **Directory Isolation**: All test files generated during code review MUST be stored under:
   `tests/codereview/<YYYYMMDD_HHMMSS>/` (e.g., `tests/codereview/20260731_211500/test_category1_fixes.py`).
2. **Category-by-Category Fixes**: Execute code changes sequentially by category.
3. **Dedicated Test Suite per Category**: Create unit tests verifying each fix in the timestamped directory:
   ```bash
   PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/codereview/<YYYYMMDD_HHMMSS>/test_category<N>_fixes.py -v
   ```
4. **Verification Before Completion**: Ensure 100% of category tests pass before proceeding to the next category.

---

### Phase 4: Walkthrough Documentation & Git Integration
1. **Update Walkthrough Artifact**: Maintain a comprehensive `walkthrough.md` documenting all changes made, root cause explanations, and test results.
2. **Commit & Local Merge**:
   - Commit feature branch changes cleanly:
     ```bash
     git add .
     git commit -m "refactor(audit): implement 4-phase code review fixes..."
     ```
   - Merge into `main` branch:
     ```bash
     git checkout main
     git merge <feature-branch>
     ```
3. **Post-Merge Test Verification**: Re-run the test suite on `main` to guarantee zero regressions:
   ```bash
   PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/codereview/<YYYYMMDD_HHMMSS>/ -v
   ```
4. **Clean Up Worktree/Branch**: Remove temporary feature worktree and branch once merged.

---

## Best Practices & Common Mistakes

| Mistake | Prevention |
|---------|------------|
| Modifying code during Phase 1 review | Keep Phase 1 strictly read-only. Present problem list first. |
| Hardcoding untranslated UI strings in new code | Wrap all user-facing strings in `tr(...)` and guard placeholder formatting with `try...except (TypeError, ValueError)`. |
| Placing test files directly in `tests/` root | Store all code review test suites inside `tests/codereview/<YYYYMMDD_HHMMSS>/`. |
| Skipping automated tests per category | Write dedicated test files for every fix batch before claiming completion. |
| Overwriting background task handles | Maintain lists of active background operations rather than scalar attributes. |
| Neglecting post-merge test run | Always run full test suite on `main` branch after merge completes. |
