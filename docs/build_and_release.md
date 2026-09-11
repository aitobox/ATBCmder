# ATBCmder macOS Build & Release Guide

This document outlines the steps to package and release ATBCmder for macOS, prioritizing the Mac App Store (MAS), with a fallback to independent DMG distribution.

## Prerequisites
- macOS machine with Xcode Command Line Tools installed.
- Conda environment named `ATBCmder` with all dependencies installed.
- `nuitka` installed in the conda environment.
- Apple Developer Account with certificates installed in Keychain Access:
  - For MAS: `3rd Party Mac Developer Application` and `3rd Party Mac Developer Installer`.
  - For DMG: `Developer ID Application`.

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

When releasing a new version, push a git tag matching `v*` (e.g., `v1.8.0`):

```bash
git tag v1.8.0
git push origin v1.8.0
```

The GitHub Actions workflow (`.github/workflows/release.yml`) will automatically:
1. **Parallel Compilation (Matrix)**:
   - Compile `arm64` on `macos-14` (Apple Silicon).
   - Compile `x86_64` on `macos-13` (Intel).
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

