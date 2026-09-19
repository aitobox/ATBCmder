---
name: macos-release-builder
description: General macOS packaging and GitHub Actions release workflow generator. Configures multi-arch DMG/PKG builds, Apple codesign/notarization, App Store sandboxing, and AppKit anti-crash linker parameters.
---

# macOS Release Builder Skill

## Overview

A general-purpose skill for configuring, generating, and customizing automated GitHub Actions packaging and release pipelines (`.github/workflows/release.yml`) for macOS applications.

The skill provides end-to-end support for:
- Multi-architecture matrix builds (Apple Silicon `arm64`, Intel `x86_64`, or `Universal 2` fat binaries).
- Dual distribution channels: Developer ID signed & notarized `.dmg` images for direct distribution, and sandboxed `.pkg` installers signed for the Mac App Store.
- Automated tag-triggered GitHub Releases with release notes and asset uploads.
- **Mandatory AppKit Sandbox Anti-Crash Linker Parameters** (`LDFLAGS="-Wl,-needed_framework,AppKit"`) to prevent process termination under macOS App Sandbox.

> **Note on Generality**: This skill is agnostic to specific UI frameworks or Python library versions. Project-specific dependency constraints (e.g. pinned library versions for legacy OS targets) belong in the target repository's `pyproject.toml` or `requirements.txt`.

---

## Triggering Conditions

Activate this skill when:
- The user asks to configure, generate, or update macOS GitHub Actions packaging and release workflows.
- The user requests automated DMG / PKG packaging, code signing, notarization, or tag-based releases.
- The user encounters macOS App Sandbox launch crashes (`_RegisterApplication abort()`, `SIGABRT`) and needs sandboxed packaging parameters.
- The user invokes `macos-release-builder` or asks "配置打包发布工作流".

---

## Interactive Questionnaire Workflow

When invoked, the agent **MUST** collect the user's requirements across three dimensions before generating the workflow. If not already specified in the user's prompt, the agent should ask:

### 1. Target Architecture (适配架构)
- **Both (`both`) [Recommended]**: Builds both Apple Silicon (`arm64`) on GitHub `macos-14` and Intel (`x86_64`) on an Intel runner. If App Store PKG is enabled, merges both architectures into a Universal 2 fat binary using `lipo`.
- **ARM64 (`arm64`)**: Builds exclusively for Apple Silicon (M1/M2/M3/M4) on cloud `macos-14` runners.
- **X86_64 (`x86_64`)**: Builds exclusively for Intel Macs using a self-hosted runner `[self-hosted, macOS, X64]` or GitHub Enterprise `macos-13`.

### 2. Packaging Format (安装包格式)
- **Both (`both`) [Recommended]**: Generates both `.dmg` disk images (Developer ID signed & Apple notarized for website distribution) and `.pkg` installers (sandboxed and signed for Mac App Store upload).
- **DMG Only (`dmg`)**: Generates only `.dmg` installers for direct distribution.
- **PKG Only (`pkg`)**: Generates only `.pkg` installers for Mac App Store submission via Transporter.

### 3. Automated GitHub Release (自动建立 Release)
- **Yes (`yes`) [Recommended]**: When a version tag (e.g. `v1.0.0` or `1.0.0`) is pushed, automatically creates a GitHub Release and attaches all generated DMG / PKG packages.
- **No (`no`)**: Compiles packages and saves them as GitHub Actions Workflow Artifacts without publishing a public GitHub Release.

---

## AppKit Sandbox Anti-Crash Specification (沙盒防闪退核心规范)

### 1. The Sandbox Launch Crash Problem
When distributing macOS applications through the Mac App Store or TestFlight, the application must run with the App Sandbox entitlement (`com.apple.security.app-sandbox = true`).

Under macOS App Sandbox, the kernel enforces strict sandbox filters that block Mach lookups for LaunchServices (`com.apple.coreservices.launchservicesd`).

If an application binary (compiled via Nuitka, PyInstaller, C/C++, or Rust) is not linked against `AppKit.framework` at build time, `dyld` skips the early application check-in (`_LSApplicationCheckIn`) during process bootstrap. Later, when the GUI framework (Qt, PySide, Cocoa, SDL, etc.) attempts to initialize `NSApplication`, `_RegisterApplication` attempts to contact `launchservicesd`. Because the sandbox denies this Mach lookup, the process terminates immediately with:
```text
Exception Type:  EXC_CRASH (SIGABRT)
Application Specific Information:
abort() called
_RegisterApplication() failed to register with LaunchServices
```

### 2. The Universal Solution: `-Wl,-needed_framework,AppKit`
To resolve this issue permanently, the linker must be instructed to record `AppKit.framework` in the Mach-O binary's `LC_LOAD_DYLIB` load commands, even if the main entry point does not directly reference AppKit symbols.

The standard Apple `ld64` linker flag is:
```bash
-Wl,-needed_framework,AppKit
```

### 3. Workflow & Build Integration
The generated `.github/workflows/release.yml` automatically enforces this parameter across all build steps:
```yaml
      - name: Compile and Package Target (${{ matrix.type }} ${{ matrix.arch }})
        run: ./scripts/ci/build_target.sh ${{ matrix.type }} ${{ matrix.arch }}
        env:
          MACOSX_DEPLOYMENT_TARGET: "12.0"
          LDFLAGS: "-Wl,-needed_framework,AppKit"
```

For custom build scripts or compilation commands, ensure this parameter is passed:
- **Nuitka**: Pass `--clang-flag=-Wl,-needed_framework,AppKit` or export `LDFLAGS="-Wl,-needed_framework,AppKit"`.
- **Clang / GCC**: Pass `-Wl,-needed_framework,AppKit`.
- **PyInstaller**: Set `export LDFLAGS="-Wl,-needed_framework,AppKit"` before invoking PyInstaller.

### 4. Binary Verification Command
To verify that a compiled binary includes the required AppKit load command:
```bash
otool -L YourApp.app/Contents/MacOS/YourBinary | grep AppKit
# Expected output:
# /System/Library/Frameworks/AppKit.framework/Versions/C/AppKit (compatibility version 45.0.0, current version ...)
```

---

## Execution: Generating the Workflow

Run the workflow generation CLI engine with the user's answers:

```bash
python scripts/ci/generate_release_workflow.py \
    --arch <arm64|x86_64|both> \
    --package-type <dmg|pkg|both> \
    --create-release <yes|no> \
    --arm-runner <cloud|self-hosted> \
    --x86-runner <self-hosted|macos-13> \
    --output .github/workflows/release.yml
```

### Common Presets

#### 1. Full Multi-Architecture Universal Release (Universal DMG + PKG)
```bash
python scripts/ci/generate_release_workflow.py --arch both --package-type both --create-release yes
```

#### 2. Pure Apple Silicon DMG
```bash
python scripts/ci/generate_release_workflow.py --arch arm64 --package-type dmg --create-release yes
```

#### 3. Cloud-Only Enterprise x86 Runner (`macos-13`)
```bash
python scripts/ci/generate_release_workflow.py --arch both --package-type both --create-release yes --x86-runner macos-13
```

---

## Prerequisite Secrets Checklist

The workflow relies on standard Apple developer certificates stored in GitHub Secrets:

| Secret Name | Purpose | Required For |
|---|---|---|
| `APPLE_ID` | Apple ID email for `notarytool` | DMG notarization |
| `APPLE_PASSWORD` | App-Specific Password from appleid.apple.com | DMG notarization |
| `APPLE_TEAM_ID` | 10-character Apple Developer Team ID (e.g. `WC7C59Q92T`) | All builds |
| `MAC_CERTS_P12_BASE64` | Base64-encoded `.p12` containing Developer ID and Store certificates | Code signing |
| `MAC_CERTS_PASSWORD` | Password protecting the `.p12` certificate file | Keychain import |
| `MAC_PROVISION_PROFILE_BASE64` | Base64-encoded Provisioning Profile for sandboxed App Store builds | App Store PKG |

---

## Verification & Release Triggering

### 1. Validate Workflow Lint and Linker Rules
```bash
pytest tests/test_ci_workflow_lint.py tests/test_generate_release_workflow.py -v
```

### 2. Triggering a Release
Push a Git version tag to trigger the pipeline:
```bash
git add .github/workflows/release.yml
git commit -m "ci: update release workflow"
git push origin main

# Tag and trigger
git tag v1.8.1
git push origin v1.8.1
```
