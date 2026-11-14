# Spec: Issue #208 — Deep manual audit of modules covered only by static analysis and tests

## Context
Batch 0 of the second-round audit plan (`docs/codereview/project_fix_plan_2026-11-13.md`).
Round 2 could not run its four parallel domain audits because the configured sub-agent
model (`gemini-3.1-flash-lite-free`) returned HTTP 404. The modules in the plan's
"Not reviewed in depth" section got ruff and tests only.

## Decisions
- **Sub-agent model**: the audits run as Claude Code sub-agents on the session model
  (inheriting the parent model), which removes the dependency on the dead third-party
  model id. Nothing in this repository configured that id, so there is no repository
  file to change; the plan records the new setting.
- **Read-only audits**: the four domain passes do not edit source. Each returns findings
  with file:line, trigger, and confidence.
- **Verification**: every finding kept in the plan is re-read by the lead (Confirmed) or
  reproduced (Verified). Findings that do not survive are dropped, not filed.
- **Output**: findings are appended to the plan as Category 5 with a Batch 5 sequence,
  and filed as issues under epic #197 grouped by fix locality. Fixes are out of scope —
  they belong to the filed issues (subtask scope guard).
- **No user-visible text** is added by this issue, so no catalog changes.

## Domains
1. File ops / concurrency: `core/stream_copy_worker.py`, `worker/io_engine.py`,
   `vfs/network_transfer.py`, `core/transfer_queue.py`, `core/elevated_helper.py`,
   `sync_dirs_*.py`.
2. VFS / security: `vfs/**`, `cloud_auth.py`, `core/config.py`, `hotkeys.py`,
   `session_manager.py`, `upgrade_manager.py`, `license_service.py`, `semantic_*.py`,
   `llm_config.py`, `core/atbsys/**`, `core/mole/**`.
3. Model / panels: `core/fs_model.py`, `fs_loaders.py`, `fs_icons.py`, `tree_model.py`,
   `vfs_table_model.py`, `ui/main_window*.py`, `file_panel.py`, `file_table_view.py`,
   `breadcrumb_bar.py`, `search_dlg.py`, `archive_dlg.py`.
4. Secondary UI / i18n: `ui/editor/**`, `image_editor.py`, `diff_viewer.py`,
   `ui/universal_viewer/*_panel.py`, `ui/options/**`, `ui/tutorial/**`,
   `ui/system_tools/{clean,recent_changes,system_status}_panel.py`.

## Task list
- [x] Task 1: Replace the dead sub-agent model with the session model and record it in the plan
- [x] Task 2: Run four read-only domain audits
- [x] Task 3: Verify each finding (re-read or reproduce); drop the ones that do not hold
- [x] Task 4: Append verified findings and batch sequencing to the plan
- [x] Task 5: File grouped issues under epic #197 and link them from the plan
- [x] Task 6: Full test suite + ruff show no new failures against the baseline
- [x] Task 7: grill-me audit of the deliverables
