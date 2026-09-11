# Design Specification: GitHub Actions Multi-Architecture Build & Release Pipeline

## Overview

This specification details the architecture and implementation design for an automated build and release pipeline running on GitHub Actions. Triggered upon pushing a Git version tag (e.g., `v1.8.0`), the pipeline cross-builds ATBCmder into three production-ready installation packages without modifying any existing local build scripts:

1. `ATBCmder-<version>-arm64.dmg`: Direct-distribution disk image for Apple Silicon, signed with `Developer ID Application`, Hardened Runtime enabled, and notarized via Apple Notary Service.
2. `ATBCmder-<version>-x86_64.dmg`: Direct-distribution disk image for Intel x86_64, signed with `Developer ID Application`, Hardened Runtime enabled, and notarized via Apple Notary Service.
3. `ATBCmder-<version>-universal.pkg`: Dual-architecture (Universal 2) installer package for the Mac App Store, combining `arm64` and `x86_64` Mach-O slices via `lipo`, signed with `3rd Party Mac Developer Application` and `3rd Party Mac Developer Installer`, with App Sandbox and embedded provisioning profile enabled.

All outputs are automatically published as assets to a new GitHub Release corresponding to the triggered tag.

---

## Requirements & Constraints

1. **Zero Impact on Existing Scripts**: Existing scripts (`scripts/build_app_dmg.sh`, `scripts/build_app_nuitka_for_store.sh`, etc.) must remain untouched. All CI-specific logic resides in `scripts/ci/` and `.github/workflows/`.
2. **Multi-Architecture Execution**: Because Python binary packages (e.g., `numpy`, `opencv-python-headless`, `psutil`) are architecture-specific, compilation must occur on native runners (`macos-14` for Apple Silicon arm64, `macos-13` for Intel x86_64).
3. **App Store Compliance for PKG**:
   - Must contain a Universal 2 bundle (both `x86_64` and `arm64` slices in all Mach-O binaries).
   - App Sandbox (`com.apple.security.app-sandbox`) enabled.
   - Self-updater modules (`upgrade_manager`, `upgrade_dialog`) excluded.
   - Embedded provisioning profile (`certs/ATBCmder_MAC_Profile.provisionprofile`) injected.
   - Console window disabled (`--macos-disable-console`).
   - Binary patch for `itms-services` string applied.
4. **Direct Distribution Compliance for DMG**:
   - Hardened Runtime enabled without sandbox restrictions.
   - In-app upgrade manager preserved.
   - Codesigned with `Developer ID Application` with secure timestamps.
   - Notarized via `xcrun notarytool` and ticket stapled via `xcrun stapler`.
5. **Headless & Secure Keychain Management**:
   - Dynamic ephemeral keychain creation and cleanup.
   - Explicit partition list authorization (`security set-key-partition-list`) to avoid UI password prompts.
   - Secrets decrypted from GitHub Action repository secrets (`MAC_CERTS_P12_BASE64`, `MAC_CERTS_PASSWORD`, `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID`).

---

## Pipeline Architecture

```
[Git Tag: v* / workflow_dispatch]
       │
       ├─────────────────────────────────────────────────────────────────────────┐
       ▼ (Parallel Matrix Compilation)                                           ▼ (Parallel Matrix Compilation)
 ┌──────────────────────┐ ┌────────────────────────┐   ┌──────────────────────┐ ┌────────────────────────┐
 │ Job: dmg-arm64       │ │ Job: dmg-x86_64        │   │ Job: store-arm64     │ │ Job: store-x86_64      │
 │ Runner: macos-14     │ │ Runner: macos-13       │   │ Runner: macos-14     │ │ Runner: macos-13       │
 │ Arch: arm64          │ │ Arch: x86_64           │   │ Arch: arm64          │ │ Arch: x86_64           │
 └──────────┬───────────┘ └───────────┬────────────┘   └──────────┬───────────┘ └───────────┬────────────┘
            │                         │                           │                         │
            │ Artifact: arm64 DMG     │ Artifact: x86_64 DMG      └────────────┬────────────┘
            │                         │                                        │ Intermediate Artifacts:
            │                         │                                        │ store-{arch}-app.tar.gz
            │                         │                                        ▼
            │                         │                        ┌────────────────────────────────────────┐
            │                         │                        │ Job: package-universal-pkg             │
            │                         │                        │ Runner: macos-14                       │
            │                         │                        │ 1. Unpack arm64 & x86_64 .app bundles  │
            │                         │                        │ 2. lipo merge all Mach-O files         │
            │                         │                        │ 3. Inject sandbox & provisionprofile   │
            │                         │                        │ 4. Deep sign (3rd Party Mac Dev App)   │
            │                         │                        │ 5. productbuild (Installer Cert)       │
            │                         │                        └───────────────────┬────────────────────┘
            │                         │                                            │ Artifact: Universal PKG
            ▼                         ▼                                            ▼
   ┌────────────────────────────────────────────────────────────────────────────────────────────────────┐
   │ Job: publish-release                                                                               │
   │ Runner: macos-14 / ubuntu-latest                                                                   │
   │ 1. Download all 3 artifacts:                                                                       │
   │    - ATBCmder-<version>-arm64.dmg                                                                  │
   │    - ATBCmder-<version>-x86_64.dmg                                                                 │
   │    - ATBCmder-<version>-universal.pkg                                                              │
   │ 2. Create GitHub Release for the tag and attach the 3 artifacts                                    │
   │ 3. Generate automated release changelog                                                            │
   └────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## Detailed Component Specifications

### 1. Keychain Management: `scripts/ci/setup_keychain.sh`
- **Purpose**: Creates an ephemeral macOS keychain on the runner, decodes and imports the p12 certificates, and sets ACLs to prevent interactive codesigning prompts.
- **Inputs**:
  - `MAC_CERTS_P12_BASE64`: Base64 encoded p12 bundle.
  - `MAC_CERTS_PASSWORD`: Password for the p12 bundle.
- **Workflow**:
  1. Generate unique keychain name `build-$$.keychain-db` and random password.
  2. Create keychain via `security create-keychain`.
  3. Unlock keychain and set 21600s (6h) timeout.
  4. Decode base64 secret to temp p12 file.
  5. Import certificates into keychain allowing `/usr/bin/codesign`, `/usr/bin/productbuild`, and `/usr/bin/pkgbuild`.
  6. Execute `security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k <password> <keychain>`.
  7. Add temporary keychain to user search list via `security list-keychains -d user -s ...`.
  8. Output identity names found via `security find-identity -v -p codesigning`.
  9. Export `KEYCHAIN_PATH` and `KEYCHAIN_PASSWORD` environment variables.
- **Teardown**: A companion command or flag (`--cleanup`) deletes the keychain and unlinks temporary files.

### 2. Matrix Compilation Script: `scripts/ci/build_target.sh`
- **Usage**: `./scripts/ci/build_target.sh <type: dmg|store> <arch: arm64|x86_64>`
- **Workflow**:
  1. Patch stdlib `urllib/parse.py` for the `itms-services` literal scanner fix.
  2. Verify or generate icon file (`scripts/build_icons.sh`).
  3. Resolve version string from git tag or default.
  4. Execute Nuitka compilation:
     - Common flags: `--standalone`, `--macos-create-app-bundle`, `--macos-app-icon`, `--macos-app-name=ATBCmder`, `--enable-plugin=pyside6`, `--include-qt-plugins=sensible,multimedia`, `--include-package-data=atbcmder...`, `--include-data-dir=resource=resource`.
     - When `type == dmg`:
       - Include in-app upgrade logic.
       - Entitlements: Non-sandboxed Hardened Runtime (`allow-unsigned-executable-memory`, `disable-library-validation`, `allow-jit`).
       - Deep sign with `Developer ID Application`.
       - Create DMG via `hdiutil create` with `/Applications` shortcut.
       - Sign DMG with `Developer ID Application`.
       - If `APPLE_ID` and `APPLE_PASSWORD` are present, submit to `xcrun notarytool` and staple via `xcrun stapler staple`.
       - Move DMG to `build/dist/ATBCmder-${VERSION}-${ARCH}.dmg`.
     - When `type == store`:
       - Exclude self-updater: `--nofollow-import-to=atbcmder.core.upgrade_manager`, `--nofollow-import-to=atbcmder.ui.upgrade_dialog`.
       - Add `--macos-disable-console`.
       - Package the compiled bundle as `build/dist/store-${ARCH}-app.tar.gz` (preserving POSIX permissions and symlinks).

### 3. Universal Binary Merging: `scripts/ci/merge_universal_app.py`
- **Purpose**: Merges two `.app` directory trees (`store-arm64` and `store-x86_64`) into a single Universal 2 `.app` bundle.
- **Mechanism**:
  1. Unpack `store-arm64-app.tar.gz` and `store-x86_64-app.tar.gz` into separate directories.
  2. Initialize output bundle `ATBCmder-universal.app`.
  3. Walk the file trees:
     - Symlinks: Replicate symlink targets accurately without dereferencing.
     - Mach-O binaries (detected by magic numbers: `0xfeedface`, `0xfeedfacf`, `0xcafebabe`):
       - If both files exist in arm64 and x86_64 trees, run `lipo -create <arm_path> <x86_path> -output <out_path>`.
       - If a binary is already a universal fat binary, copy directly.
       - Run `lipo -info <out_path>` and verify output contains both `x86_64` and `arm64`.
     - Non-binary files (resources, plists, localizations, icons): Copy from source and verify identity.
  4. Ensure directory permissions (0755) and binary permissions (0755).

### 4. App Store PKG Packaging: `scripts/ci/package_store_pkg.sh`
- **Purpose**: Takes `ATBCmder-universal.app`, applies App Store sandbox qualifications, signs with App Store developer certificates, and creates the distribution PKG.
- **Workflow**:
  1. Inject `certs/ATBCmder_MAC_Profile.provisionprofile` into `Contents/embedded.provisionprofile`.
  2. Inject `Contents/Resources/qt.conf` to prevent Qt sandbox initialization crashes.
  3. Update `Info.plist` with required App Store keys (`CFBundleSupportedPlatforms = ["MacOSX"]`, `LSMinimumSystemVersion = 12.0`, `ITSAppUsesNonExemptEncryption = false`, category, permissions strings).
  4. Generate sandboxed `entitlements.plist` (`com.apple.security.app-sandbox`, network client, user-selected files, `allow-unsigned-executable-memory`, `disable-library-validation`, `allow-jit`).
  5. Run `scripts/patch_itms_services.py` binary scan.
  6. Remove quarantine attributes (`xattr -cr`).
  7. Deep sign all internal `.so`, `.dylib`, and `.framework` files with `3rd Party Mac Developer Application` (without `--options runtime`).
  8. Sign the main app bundle with `3rd Party Mac Developer Application` + `--options runtime` + entitlements.
  9. Run `productbuild --component "$APP_BUNDLE" /Applications --sign "3rd Party Mac Developer Installer" "$PKG_PATH"`.
  10. Validate signature with `pkgutil --check-signature "$PKG_PATH"`.
  11. Move to `build/dist/ATBCmder-${VERSION}-universal.pkg`.

### 5. GitHub Actions Workflow: `.github/workflows/release.yml`
- **Triggers**:
  - `push: tags: ['v*']`
  - `workflow_dispatch`
- **Permissions**: `contents: write`
- **Jobs**:
  - `build-matrix`:
    - Matrix:
      - `{ target: dmg-arm64, os: macos-14, type: dmg, arch: arm64 }`
      - `{ target: dmg-x86_64, os: macos-13, type: dmg, arch: x86_64 }`
      - `{ target: store-arm64, os: macos-14, type: store, arch: arm64 }`
      - `{ target: store-x86_64, os: macos-13, type: store, arch: x86_64 }`
    - Steps:
      - Checkout repo
      - Setup Python 3.12 with pip cache
      - Install build requirements (`pip install -e . nuitka`)
      - Setup Keychain (`scripts/ci/setup_keychain.sh`)
      - Run `scripts/ci/build_target.sh ${{ matrix.type }} ${{ matrix.arch }}`
      - Upload artifacts
      - Teardown Keychain (`if: always()`)
  - `build-universal-pkg`:
    - Needs: `build-matrix`
    - Runs on: `macos-14`
    - Steps:
      - Checkout repo & setup Python
      - Download `store-arm64` and `store-x86_64` artifacts
      - Run `scripts/ci/merge_universal_app.py`
      - Setup Keychain (`scripts/ci/setup_keychain.sh`)
      - Run `scripts/ci/package_store_pkg.sh`
      - Upload `ATBCmder-${VERSION}-universal.pkg` artifact
      - Teardown Keychain (`if: always()`)
  - `publish-release`:
    - Needs: `[build-matrix, build-universal-pkg]`
    - Runs on: `ubuntu-latest`
    - Steps:
      - Download all 3 final artifacts:
        - `ATBCmder-*-arm64.dmg`
        - `ATBCmder-*-x86_64.dmg`
        - `ATBCmder-*-universal.pkg`
      - Create GitHub Release for the tag using `softprops/action-gh-release@v2` or `gh release create`.
      - Upload all 3 release files as assets.

---

## Verification Plan

1. **Local Syntax & Execution Checks**:
   - Validate bash syntax (`bash -n scripts/ci/*.sh`).
   - Validate python syntax (`python3 -m py_compile scripts/ci/*.py`).
   - Test `scripts/ci/merge_universal_app.py` logic with mock arm64/x86_64 binary trees to ensure `lipo` merging, symlink handling, and error checking work correctly.
2. **Workflow Linting**:
   - Check YAML syntax and action schemas for `.github/workflows/release.yml`.
3. **End-to-End Verification**:
   - Trigger via Git Tag push or GitHub Actions `workflow_dispatch` on the remote repository.
   - Verify all 4 parallel matrix jobs succeed.
   - Verify universal package job successfully merges architectures and signs PKG.
   - Verify GitHub Release is created with all 3 assets attached.
