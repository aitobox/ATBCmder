# Design Specification: Non-App-Store DMG Build Script (`build_app_dmg.sh`)

## Overview

This specification details the design for `scripts/build_app_dmg.sh`, a script designed to compile ATBCmder using Nuitka, sign it with a Developer ID Application certificate, package it into a `.dmg` disk image for direct distribution (outside the Mac App Store), and optionally submit it to Apple's Notary service.

Unlike the Mac App Store build script (`build_app_nuitka_for_store.sh`), the DMG build targets direct downloading and installation by users. Thus, it does not enforce App Sandbox limitations (giving ATBCmder full file system access as a dual-pane file manager), while preserving macOS Hardened Runtime protections and code signing integrity.

## Goals

1. **Multi-Architecture Support**: Support command-line selection for `arm64` (aarch64), `x86_64` (Intel), or `all` (sequential build for both architectures). If unspecified, default to the current host architecture (`uname -m`).
2. **Developer ID Signing**: Apply deep codesign using `Developer ID Application` certificate with Hardened Runtime enabled (`--options runtime`).
3. **Unrestricted File Manager Entitlements**: Exclude `com.apple.security.app-sandbox` so the app has native file system permissions, while including necessary PySide6 runtime exemptions (`allow-unsigned-executable-memory`, `disable-library-validation`, `allow-jit`).
4. **DMG Packaging**: Package the signed `.app` bundle alongside an `/Applications` shortcut into a compressed `.dmg` file (`UDZO` format) and sign the DMG.
5. **Automated Notarization (Optional)**: Automatically submit the DMG to `xcrun notarytool` and staple the notarization ticket with `xcrun stapler` when notary credentials (`NOTARY_PROFILE` or `APPLE_ID`/`APPLE_PASSWORD`) are present.

## Command-Line Usage

```bash
# Build for specific architecture
./scripts/build_app_dmg.sh arm64
./scripts/build_app_dmg.sh x86_64

# Build for both architectures sequentially
./scripts/build_app_dmg.sh all

# Default: detect host architecture automatically
./scripts/build_app_dmg.sh
```

## Architecture & Workflow

```
                        +----------------------------+
                        |  CLI Input: arm64/x86_64   |
                        +--------------+-------------+
                                       |
                                       v
                        +----------------------------+
                        |  Nuitka Build (--standalone|
                        |   --macos-target-arch=...) |
                        +--------------+-------------+
                                       |
                                       v
                        +----------------------------+
                        | Inject qt.conf &           |
                        | Non-Sandboxed Entitlements |
                        +--------------+-------------+
                                       |
                                       v
                        +----------------------------+
                        | Deep Sign (.dylib/so/      |
                        | Frameworks & App Bundle)   |
                        | with Developer ID          |
                        +--------------+-------------+
                                       |
                                       v
                        +----------------------------+
                        | Create & Sign DMG via      |
                        | hdiutil & codesign         |
                        +--------------+-------------+
                                       |
                                       v
                        +----------------------------+
                        |  Notarize (xcrun notarytool|
                        |  submit & stapler staple)  |
                        +----------------------------+
```

## Detailed Pipeline Steps

### 1. Environment & Variable Initialization
- Shell: `bash` with `set -e` for strict error handling.
- App Metadata:
  - `APP_NAME="ATBCmder"`
  - `BUNDLE_ID="com.aitobox.atbcmder"`
  - `APP_VERSION="1.0.1"`
  - `DEV_ID_CERT`: Defaults to `Developer ID Application: Shanghai Tianzhi Cloud Information Technology Co., LTD (WC7C59Q92T)` (can be overridden via environment variable).
- Target Architecture Resolution:
  - `arm64` / `aarch64` -> `arm64`
  - `x86_64` / `amd64` / `intel` -> `x86_64`
  - `all` -> Loops over `arm64` then `x86_64`.
  - Default -> `uname -m` mapped to standard architecture string.

### 2. Nuitka Compilation
Execute Nuitka standalone build targeted to `$TARGET_ARCH`:
- Python entry point: `run_atbcmder.py` with `PYTHONPATH=src`.
- Flags: `--standalone`, `--macos-create-app-bundle`, `--macos-app-icon`, `--enable-plugin=pyside6`, `--include-qt-plugins=sensible,multimedia`, `--macos-target-arch=$TARGET_ARCH`, etc.
- Output directory: `build/${TARGET_ARCH}` (isolated build directory per architecture).

### 3. Application Metadata & Entitlements Injection
- **Qt Config Fix**: Write `Contents/Resources/qt.conf` to prevent PySide6 crash in certain macOS environments.
- **Info.plist Configuration**: Set `CFBundleIdentifier`, `CFBundleShortVersionString`, `CFBundleVersion`, `LSMinimumSystemVersion` (12.0), `CFBundleSupportedPlatforms` (`["MacOSX"]`), `NSCameraUsageDescription`, `NSMicrophoneUsageDescription`.
- **Entitlements**: Generate `build/entitlements.dmg.plist` containing:
  - `com.apple.security.cs.allow-unsigned-executable-memory = true`
  - `com.apple.security.cs.disable-library-validation = true`
  - `com.apple.security.cs.allow-jit = true`
  - *(Note: `com.apple.security.app-sandbox` is explicitly excluded)*.

### 4. Deep Code Signing
1. Remove quarantine xattrs: `xattr -cr "$APP_BUNDLE"`.
2. Fix non-executable data file permissions in `Contents/MacOS`.
3. Sign internal binaries (`.dylib`, `.so`, executables) and `.framework` directories:
   `codesign --force --sign "$DEV_ID_CERT" --options runtime "$file"`
4. Main App Bundle Signing:
   `codesign --force --verify --verbose --sign "$DEV_ID_CERT" --options runtime --entitlements "$ENTITLEMENTS_FILE" "$APP_BUNDLE"`

### 5. DMG Creation & Signing
1. Create temporary directory: `TMP_DIR=$(mktemp -d)`.
2. Copy `$APP_BUNDLE` into `$TMP_DIR/`.
3. Create symlink: `ln -s /Applications "$TMP_DIR/Applications"`.
4. Output path: `build/ATBCmder-${APP_VERSION}-${TARGET_ARCH}.dmg`.
5. Create DMG: `hdiutil create -volname "$APP_NAME" -srcfolder "$TMP_DIR" -ov -format UDZO "$DMG_PATH"`.
6. Sign DMG: `codesign --force --sign "$DEV_ID_CERT" "$DMG_PATH"`.
7. Cleanup temporary directory.

### 6. Apple Notarization Pipeline
Check for credentials in environment (`NOTARY_PROFILE` or `APPLE_ID` & `APPLE_PASSWORD`):
- If `NOTARY_PROFILE` set:
  `xcrun notarytool submit "$DMG_PATH" --keychain-profile "$NOTARY_PROFILE" --wait`
- Else if `APPLE_ID` & `APPLE_PASSWORD` set:
  `xcrun notarytool submit "$DMG_PATH" --apple-id "$APPLE_ID" --password "$APPLE_PASSWORD" --team-id "$TEAM_ID" --wait`
- On successful submission:
  `xcrun stapler staple "$DMG_PATH"`
- If no credentials found:
  Display warning notice that DMG code signing is complete but notarization was skipped.

## File Artifacts Created / Modified

- `scripts/build_app_dmg.sh` [NEW]
