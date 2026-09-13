---
name: macos-release-builder
description: Use when configuring, generating, or customizing GitHub Actions macOS packaging and release workflows for ATBCmder
---

# macOS Release Builder Skill

## Overview

Configures and generates a tailored GitHub Actions automated packaging and release workflow (`.github/workflows/release.yml`) for ATBCmder on macOS. When users push a Git tag (such as `v1.8.0`), GitHub Actions automatically executes parallel compilation, code signing, notarization, Mac App Store sandboxing, and optional GitHub Release publication.

## Triggering Conditions

Use this skill when:
- The user requests configuring, generating, or updating GitHub Actions packaging and release pipelines.
- The user asks about automated DMG / PKG packaging, tag-triggered releases, or GitHub Actions CI/CD for macOS.
- The user explicitly mentions `macos-release-builder` or "配置打包发布工作流".

## Interactive Questionnaire Workflow

When invoked, the agent **MUST** collect the user's requirements across three dimensions. If the user has not specified these in their prompt, the agent should use the `ask_question` tool to inquire:

### 1. Target Architecture (适配架构)
- **Both (`both`)**: Compiles both Apple Silicon (`arm64`) and Intel (`x86_64`). If PKG is selected, merges them into a Universal 2 fat binary.
- **ARM64 (`arm64`)**: Compiles exclusively for Apple Silicon on GitHub-hosted `macos-14` runners.
- **X86_64 (`x86_64`)**: Compiles exclusively for Intel Macs using a self-hosted runner `[self-hosted, macOS, X64]` or `macos-13`.

### 2. Packaging Format (安装包类型)
- **Both (`both`)**: Builds direct-distribution DMG files (Developer ID signed & notarized) AND Mac App Store PKG files (sandboxed & Store signed).
- **DMG Only (`dmg`)**: Builds only `.dmg` disk images for direct download.
- **PKG Only (`pkg`)**: Builds only `.pkg` installers suitable for Mac App Store upload via Transporter.

### 3. Automated GitHub Release (自动建立 Release)
- **Yes (`yes`)**: When a Git tag matching `v*` or `[0-9]+.*` is pushed, automatically creates a GitHub Release and attaches all generated packages to release assets.
- **No (`no`)**: Compiles and uploads build artifacts to GitHub Actions Artifacts for manual download, without creating a public GitHub Release.

---

## Execution: Generating the Workflow

Run the workflow generation CLI engine with the user's chosen options:

```bash
python scripts/ci/generate_release_workflow.py \
    --arch <arm64|x86_64|both> \
    --package-type <dmg|pkg|both> \
    --create-release <yes|no> \
    --output .github/workflows/release.yml
```

### Example Configurations

#### 1. Full Multi-Architecture Universal Release (Default Recommended)
```bash
python scripts/ci/generate_release_workflow.py --arch both --package-type both --create-release yes
```
- **Matrix**: `dmg-arm64`, `dmg-x86_64`, `store-arm64`, `store-x86_64`
- **Assembly**: `build-universal-pkg` merges ARM64 and X86_64 store bundles into `ATBCmder-universal.pkg`.
- **Release**: Publishes `ATBCmder-<version>-arm64.dmg`, `ATBCmder-<version>-x86_64.dmg`, and `ATBCmder-<version>-universal.pkg`.

#### 2. Pure Apple Silicon DMG Only
```bash
python scripts/ci/generate_release_workflow.py --arch arm64 --package-type dmg --create-release yes
```
- Only runs on `macos-14` cloud runners without needing an Intel runner.

#### 3. Cloud-Only Enterprise x86 Runner (`macos-13`)
```bash
python scripts/ci/generate_release_workflow.py --arch both --package-type both --create-release yes --x86-runner macos-13
```
- Uses official GitHub Enterprise `macos-13` runner instead of self-hosted runner.

---

## Prerequisite Repository Secrets Checklist

Inform the human partner that the following GitHub repository secrets must be configured under **Settings -> Secrets and variables -> Actions**:

| Secret Name | Purpose | Required For |
|---|---|---|
| `APPLE_ID` | Apple Developer account email for `notarytool` | DMG notarization |
| `APPLE_PASSWORD` | App-Specific Password (from appleid.apple.com) | DMG notarization |
| `APPLE_TEAM_ID` | 10-character Apple Developer Team ID (e.g. `WC7C59Q92T`) | All builds |
| `MAC_CERTS_P12_BASE64` | Base64-encoded `.p12` containing Developer ID and Store certificates | Code signing |
| `MAC_CERTS_PASSWORD` | Password protecting the `.p12` certificate file | Keychain import |
| `MAC_PROVISION_PROFILE_BASE64` | Base64-encoded `ATBCmder_MAC_Profile.provisionprofile` | App Store PKG |

---

## Verification & Triggering

### 1. Validate Workflow Syntax
```bash
eval "$(conda shell.zsh hook)" && conda activate ATBCmder && source /Users/brainzhang/work/aitobox/ATBCmder/.atb_env/token
pytest tests/test_ci_workflow_lint.py -v
```

### 2. Triggering a Release
To trigger the automated release pipeline, commit the workflow and push a version tag:
```bash
git add .github/workflows/release.yml
git commit -m "ci: configure automated release workflow"
git push origin main

# Tag and trigger
git tag v1.8.1
git push origin v1.8.1
```
