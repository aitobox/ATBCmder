# Implementation Plan: Project-Specific macOS Release Builder Skill

## Overview
Create a project-specific skill (`.agents/skills/macos-release-builder/SKILL.md`) and a workflow generation engine (`scripts/ci/generate_release_workflow.py`) that interactively queries the user on target architecture, packaging types, and release automation, then generates a tailored `.github/workflows/release.yml` configuration triggered by tag pushes.

## User Review Required

> [!IMPORTANT]
> The skill will be created under `.agents/skills/macos-release-builder/SKILL.md` so that it is scoped strictly to this project (`ATBCmder`).
> When invoked, the skill will prompt the user with 3 interactive questions:
> 1. **Target Architecture**: `arm64`, `x86_64`, or `both` (Universal)
> 2. **Packaging Format**: `dmg` only, `pkg` (Mac App Store) only, or `both`
> 3. **Automated Release**: `yes` (create GitHub Release on tag push) or `no` (actions artifacts only)

## Proposed Changes

### CI Engine

#### [NEW] [generate_release_workflow.py](file:///Users/brainzhang/work/aitobox/ATBCmder/scripts/ci/generate_release_workflow.py)
A CLI script that generates `.github/workflows/release.yml` dynamically:
- `--arch`: `arm64`, `x86_64`, or `both`
- `--package-type`: `dmg`, `pkg`, or `both`
- `--create-release`: `yes` or `no`
- `--x86-runner`: `self-hosted` (default: `[self-hosted, macOS, X64]`) or `macos-13`
- `--output`: target file path (defaults to `.github/workflows/release.yml`)

#### [NEW] [test_generate_release_workflow.py](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_generate_release_workflow.py)
Unit tests covering all permutation combinations of architecture, packaging types, and release creation, validating YAML structure with `yaml.safe_load`.

---

### Project Skill

#### [NEW] [SKILL.md](file:///Users/brainzhang/work/aitobox/ATBCmder/.agents/skills/macos-release-builder/SKILL.md)
The skill document specifying:
- Trigger conditions (e.g. user asks to configure/generate GitHub Actions packaging workflow)
- Interactive questionnaire guidance using the `ask_question` tool
- Command to run `generate_release_workflow.py`
- Required GitHub Secrets checklist
- Step-by-step release instructions (`git tag v* && git push origin v*`)

---

### Documentation & Verification

#### [MODIFY] [tests/test_ci_workflow_lint.py](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_ci_workflow_lint.py)
Add validation test for the skill directory and metadata.

#### [MODIFY] [BUILD.md](file:///Users/brainzhang/work/aitobox/ATBCmder/BUILD.md)
Document the skill and how developers can invoke it to regenerate or modify the release workflow.

---

## Verification Plan

### Automated Tests
1. Run generator unit tests:
   ```bash
   eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_generate_release_workflow.py -v
   ```
2. Run workflow lint tests:
   ```bash
   eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_workflow_lint.py -v
   ```

### Manual Verification
1. Run `python scripts/ci/generate_release_workflow.py` with test options and verify generated `.github/workflows/release.yml` syntax.
2. Confirm the skill shows up in `.agents/skills/`.
