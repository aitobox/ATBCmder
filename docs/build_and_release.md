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

## Step 1: Asset Preparation
Run the following script to generate the `AppIcon.icns` file from the high-res logo:
```bash
./scripts/build_icons.sh
```

## Step 2: Build the App
Run Nuitka to compile the Python source code into a native Apple Silicon `.app` bundle:
```bash
./scripts/build_app_nuitka.sh
```
*This will output `build/ATBCmder.app`.*

## Step 3: Mac App Store (MAS) Packaging
If you are submitting to the Mac App Store:
1. Open `./scripts/package_mas.sh` and ensure `APP_CERT` and `INSTALLER_CERT` variables match the names in your Keychain.
2. Run the packaging script:
```bash
./scripts/package_mas.sh
```
3. Use **Transporter** (available on the Mac App Store) to upload the resulting `build/ATBCmder.pkg` to App Store Connect.

## Alternative Step 3: Direct Distribution (DMG)
If MAS submission is rejected due to Sandbox restrictions, use the DMG fallback:
1. Open `./scripts/package_dmg.sh` and ensure `DEV_ID_CERT` matches your Keychain.
2. Run the packaging script:
```bash
./scripts/package_dmg.sh
```
3. (Optional but recommended) Notarize the DMG using `xcrun notarytool` before distributing it to users.

---

## Automated GitHub Actions Multi-Architecture Release

When releasing a new version, push a git tag matching `v*` (e.g., `v2.4.2`):

```bash
git tag v2.4.2
git push origin v2.4.2
```

The GitHub Actions workflow (`.github/workflows/release.yml`) will automatically:
1. **Parallel Compilation (Matrix)**:
   - Compile `arm64` on `macos-14` (Apple Silicon).
   - Compile `x86_64` on the configured `[self-hosted, macOS, X64]` runner.
   - Produce signed and notarized DMGs for each architecture.
   - Produce intermediate App Store bundles.
2. **Universal 2 PKG Assembly**:
   - Merge `arm64` and `x86_64` Mach-O binaries via `scripts/ci/merge_universal_app.py` using `lipo`.
   - Embed sandbox provisioning profile (`certs/ATBCmder_MAC_Profile.provisionprofile`).
   - Deep-sign with `3rd Party Mac Developer Application` and package with `3rd Party Mac Developer Installer`.
3. **GitHub Release Publishing**:
   - Automatically create a GitHub Release for the tag.
   - Attach all 3 artifacts:
     - `ATBCmder-<version>-arm64.dmg` (Direct distribution for Apple Silicon)
     - `ATBCmder-<version>-x86_64.dmg` (Direct distribution for Intel)
     - `ATBCmder-<version>-universal.pkg` (Mac App Store Dual-Architecture PKG)

### Required GitHub Secrets:
- `MAC_CERTS_P12_BASE64`: Base64-encoded `.p12` file containing Developer ID Application, 3rd Party Mac Developer Application, and 3rd Party Mac Developer Installer.
- `MAC_CERTS_PASSWORD`: Password for the `.p12` bundle.
- `APPLE_ID`: Apple Developer account email (for notarytool).
- `APPLE_PASSWORD`: App-Specific Password generated at appleid.apple.com (for notarytool).
- `APPLE_TEAM_ID`: 10-character Apple Developer Team ID (e.g. `WC7C59Q92T`).

