# ATBCmder macOS Build & Release Guide

This document outlines the steps to package and release ATBCmder for macOS, prioritizing the Mac App Store (MAS), with a fallback to independent DMG distribution.

## Prerequisites
- macOS machine with Xcode Command Line Tools installed.
- The actual packaging Python must have the current dependencies installed: `build_app_nuitka.sh` uses Conda `ATBCmder`; the local DMG/Store builders use `.atb_env/bin/python` when present (otherwise `python3`). CI uses `PYTHON_BIN` / setup-python.
- Python 3.12 and `nuitka==4.2.2` in the packaging environment.
- Go available on PATH; the release compiler is pinned in `src/atbsys-bridge/.go-version`.
- Install dependencies from the current checkout (`python -m pip install -e .`), including the macOS `PySide6>=6.8,<6.10` constraint for macOS 12.
- Apple Developer Account with certificates installed in Keychain Access:
  - For MAS: `3rd Party Mac Developer Application` and `3rd Party Mac Developer Installer`.
  - For DMG: `Developer ID Application`.

## Compatibility and version checks

Keep `MACOSX_DEPLOYMENT_TARGET=12.0`. Go 1.26 is the last Go series supporting macOS 12; release builds currently pin Go 1.26.10. The bridge module's language minimum remains Go 1.25. Qt 6.10 and later require macOS 13, so an existing developer environment with newer Qt must install the project's dependency constraints before packaging. The scripts check the actual Python environment used by Nuitka.

```bash
python scripts/package_metadata.py --check-runtime
python scripts/build_atbsys_bridge.py --check --arch arm64
python scripts/build_atbsys_bridge.py --arch universal --output /tmp/atbsys-release/atbsys
```

All app builders compile the current bridge source with CGO enabled and explicit architecture / minimum OS flags, then inspect its Mach-O slices. Build failures preserve the previous installed helper. Repackaging verifies the existing app version and helper architecture; it cannot relabel an old app as a new release. Keep the AppKit linker option `-Wl,-needed_framework,AppKit`.

`pyproject.toml` is the package version source. Synchronize managed files and all nine release notes using `python scripts/manage_version.py --bump patch`, then review the generated notes. `RELEASE_TAG`, when supplied, must match that source version. The build number uses full Git history unless a positive integer `BUILD_NUMBER` is explicitly supplied; use a higher number when resubmitting the same App Store version. Shallow checkouts must fetch full history or provide a build number.

Sandboxed clean/uninstall helpers receive `ATBSYS_PLAN_HOME` pointing at the app container for private plan files. `--home` and the existing whitelist continue to refer to the real user home. This storage setting does not authorize additional deletion targets.

[Packaging audit and verification (2026-10-25)](reviews/2026-10-25-packaging-audit.md)

## Step 1: Verify the Committed App Icon
`resource/AppIcon.icns` is the committed single source of truth for the macOS application icon (issue `#184`). **Do NOT run `./scripts/build_icons.sh`** during builds or releases—that script overwrites `resource/AppIcon.icns` with an icon resampled from the PNG artwork, which is a different design.

All packaging scripts verify that `resource/AppIcon.icns` exists before building and verify via `cmp -s` that the bundled `Contents/Resources/AppIcon.icns` is byte-identical. If `resource/AppIcon.icns` is missing or modified locally, restore it from Git:
```bash
git checkout -- resource/AppIcon.icns
```

## Step 2: Build the App
To compile a local development `.app` bundle using Nuitka and the `ATBCmder` Conda environment:
```bash
./scripts/build_app_nuitka.sh
```
*This outputs `build/ATBCmder.app` for the host architecture.*

For full end-to-end release packaging (including Nuitka compilation, `atbsys` bridge injection, signing, and container packaging), use the dedicated Store or DMG builders in Step 3 below.

## Step 3: Mac App Store (MAS) Packaging
- **Full end-to-end Store build and package** (compiles with Nuitka, injects `libATBLicenseKit.dylib` and `atbsys`, signs, and builds `build/ATBCmder.pkg`):
  1. Ensure `APP_CERT_NAME`, `INSTALL_CERT_NAME`, and `certs/ATBCmder_MAC_Profile.provisionprofile` in `./scripts/build_app_nuitka_for_store.sh` match your Keychain and provisioning profile.
  2. Run the Store builder:
  ```bash
  ./scripts/build_app_nuitka_for_store.sh
  ```
- **Repackaging an existing `build/ATBCmder.app`** (built via `./scripts/build_app_nuitka.sh`):
  1. Open `./scripts/package_mas.sh` and ensure `APP_CERT` and `INSTALL_CERT` variables match the names in your Keychain.
  2. Run:
  ```bash
  ./scripts/package_mas.sh
  ```
- Use **Transporter** (available on the Mac App Store) to upload the resulting `build/ATBCmder.pkg` to App Store Connect.

## Alternative Step 3: Direct Distribution (DMG)
- **Full end-to-end DMG build, signing, and notarization** (builds `arm64`, `x86_64`, or `all`, generates `build/ATBCmder-<version>-<arch>.dmg` and its `.sha256` sidecar, and optionally submits to `xcrun notarytool` + `stapler`):
  ```bash
  ./scripts/build_app_dmg.sh          # host architecture (or pass arm64, x86_64, or all)
  ```
- **Repackaging an existing `build/ATBCmder.app`** (built via `./scripts/build_app_nuitka.sh`):
  1. Open `./scripts/package_dmg.sh` and ensure `DEV_ID_CERT` matches your Keychain.
  2. Run:
  ```bash
  ./scripts/package_dmg.sh
  ```
  3. (Optional but recommended) Notarize the resulting `build/ATBCmder.dmg` using `xcrun notarytool` before distributing it to users.

---

## Automated GitHub Actions Multi-Architecture Release

When releasing a new version, push a git tag matching `v*` (e.g., `v2.9.0`):

```bash
git tag v2.9.0
git push origin v2.9.0
```

The GitHub Actions workflow (`.github/workflows/release.yml`) will automatically:
1. **Parallel Compilation (Matrix)**:
   - Compile `arm64` on `macos-latest` (or `self-hosted` ARM64 runner when selected via `workflow_dispatch`).
   - Compile `x86_64` on the configured `[self-hosted, macOS, X64]` runner.
   - Produce signed and notarized DMGs for each architecture.
   - Produce intermediate App Store bundles.
2. **Universal 2 PKG Assembly**:
   - Merge `arm64` and `x86_64` Mach-O binaries via `scripts/ci/merge_universal_app.py` using `lipo`.
   - Embed sandbox provisioning profile (`certs/ATBCmder_MAC_Profile.provisionprofile`, or `MAC_PROVISION_PROFILE_BASE64` secret when configured).
   - Deep-sign with `3rd Party Mac Developer Application` and package both the `arm64` and `universal` bundles with `3rd Party Mac Developer Installer` via `scripts/ci/package_store_pkg.sh`.
3. **GitHub Release Publishing**:
   - Automatically create a GitHub Release for the tag.
   - Attach all 4 artifacts:
     - `ATBCmder-<version>-arm64.dmg` (Direct distribution for Apple Silicon)
     - `ATBCmder-<version>-x86_64.dmg` (Direct distribution for Intel)
     - `ATBCmder-<version>-arm64.pkg` (Mac App Store Apple Silicon PKG, `LSMinimumSystemVersion` 13.0)
     - `ATBCmder-<version>-universal.pkg` (Mac App Store Dual-Architecture PKG, `LSMinimumSystemVersion` 12.0)

### Required GitHub Secrets:
- `MAC_CERTS_P12_BASE64`: Base64-encoded `.p12` file containing Developer ID Application, 3rd Party Mac Developer Application, and 3rd Party Mac Developer Installer.
- `MAC_CERTS_PASSWORD`: Password for the `.p12` bundle.
- `APPLE_ID`: Apple Developer account email (for notarytool).
- `APPLE_PASSWORD`: App-Specific Password generated at appleid.apple.com (for notarytool).
- `APPLE_TEAM_ID`: 10-character Apple Developer Team ID (e.g. `WC7C59Q92T`).
- `MAC_PROVISION_PROFILE_BASE64` *(optional if `certs/ATBCmder_MAC_Profile.provisionprofile` is not committed)*: Base64-encoded Mac App Store provisioning profile.

