# Plan: Issue #208 — Batch 0 domain audits

Spec: `docs/superpowers/specs/issue-208-deep-audit-unreviewed-modules-spec.md`

## Chunk 1 — Sub-agent model
- Launch the four audits. If the default sub-agent model (`CLAUDE_CODE_SUBAGENT_MODEL`) still
  returns 404, relaunch each one with an explicit per-call model override.
- Record the cause and the permanent fix in the plan. The setting lives in the user-level
  `~/.claude/settings.json`, which is outside this repository and not edited by this change.

## Chunk 2 — Four read-only domain audits
- File ops/concurrency, VFS/security, model/panels, secondary UI/i18n.
- Each audit returns at most 12 findings with file:line, trigger, severity, confidence and fix.
- Items already in the plan are excluded.

## Chunk 3 — Verification
- The lead re-reads the code behind every high-severity finding, and reproduces findings
  that can be checked without a network (the FTPS `FTP_TLS()` default context).

## Chunk 4 — Plan update and issues
- Append Category 5 (items 18–65) and the Batch 5 sequencing to `docs/codereview/project_fix_plan_2026-11-13.md`.
- File one issue per fix locality under epic #197 (#226–#234) and link it from each row.
- Update "Not reviewed in depth" with the remaining gaps.

## Chunk 5 — Verification gate
- `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
- `conda run -n ATBCmder ruff check src`
- No source changes, so the result must match the baseline.
