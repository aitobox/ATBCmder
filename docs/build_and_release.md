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
