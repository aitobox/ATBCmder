#!/usr/bin/env bash
# scripts/ci/package_store_pkg.sh: Package and deep-sign Universal App Store PKG
set -eo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$PROJECT_ROOT"

APP_BUNDLE="${1:-build/universal/ATBCmder.app}"
PKG_SUFFIX="${2:-universal}"

if [ ! -d "$APP_BUNDLE" ]; then
    echo "❌ Error: App bundle not found at '$APP_BUNDLE'" >&2
    exit 1
fi

APP_NAME="ATBCmder"
BUNDLE_ID="com.aitobox.atbcmder"
TEAM_ID="${APPLE_TEAM_ID:-WC7C59Q92T}"

PYTHON_BIN="${PYTHON_BIN:-python3}"
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"
PACKAGE_METADATA=$("$PYTHON_BIN" "$PROJECT_ROOT/scripts/package_metadata.py" --bundle "$APP_BUNDLE" --shell)
read -r APP_VERSION BUILD_NUMBER <<< "$PACKAGE_METADATA"
"$PYTHON_BIN" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --verify "$APP_BUNDLE/Contents/MacOS/atbsys" --arch "$PKG_SUFFIX"

# Certificate resolution
APP_CERT_NAME=$(security find-identity -v -p codesigning 2>/dev/null | grep "3rd Party Mac Developer Application:" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "")
if [ -z "$APP_CERT_NAME" ]; then
    APP_CERT_NAME="3rd Party Mac Developer Application: Shanghai Tianzhi Cloud Information Technology Co., LTD (${TEAM_ID})"
fi

INSTALL_CERT_NAME=$(security find-identity -v 2>/dev/null | grep "3rd Party Mac Developer Installer:" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "")
if [ -z "$INSTALL_CERT_NAME" ]; then
    INSTALL_CERT_NAME="3rd Party Mac Developer Installer: Shanghai Tianzhi Cloud Information Technology Co., LTD (${TEAM_ID})"
fi

PROVISION_FILE="$PROJECT_ROOT/certs/ATBCmder_MAC_Profile.provisionprofile"

if [ -n "${MAC_PROVISION_PROFILE_BASE64:-}" ]; then
    mkdir -p "$PROJECT_ROOT/certs"
    echo "$MAC_PROVISION_PROFILE_BASE64" | base64 --decode > "$PROVISION_FILE"
fi

echo "=========================================="
echo "📦 Packaging Mac App Store (${PKG_SUFFIX}) PKG"
echo "   App Bundle:     $APP_BUNDLE"
echo "   Version:        $APP_VERSION (Build $BUILD_NUMBER)"
echo "   MinOS:          $MACOSX_DEPLOYMENT_TARGET"
echo "   App Cert:       $APP_CERT_NAME"
echo "   Installer Cert: $INSTALL_CERT_NAME"
echo "=========================================="

# 1. Inject Provisioning Profile
if [ -f "$PROVISION_FILE" ]; then
    echo "📄 Injecting embedded.provisionprofile..."
    cp "$PROVISION_FILE" "$APP_BUNDLE/Contents/embedded.provisionprofile"
else
    echo "⚠️  Warning: Provisioning profile not found at $PROVISION_FILE"
fi

# 2. Inject qt.conf for PySide6 sandbox fix
mkdir -p "$APP_BUNDLE/Contents/Resources"
cat <<EOF > "$APP_BUNDLE/Contents/Resources/qt.conf"
[Paths]
Prefix = ../MacOS
Plugins = PySide6/qt-plugins
Imports = PySide6
Qml2Imports = PySide6/qml
EOF

# 3. Configure Info.plist for App Store requirements
INFO_PLIST="$APP_BUNDLE/Contents/Info.plist"
if [ -f "$PROJECT_ROOT/resource/AppIcon.icns" ]; then
    cp -f "$PROJECT_ROOT/resource/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
    if ! cmp -s "$PROJECT_ROOT/resource/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"; then
        echo "❌ Error: bundled Contents/Resources/AppIcon.icns does not match resource/AppIcon.icns." >&2
        exit 1
    fi
fi
plutil -replace CFBundleIconFile -string "AppIcon.icns" "$INFO_PLIST"
plutil -replace CFBundleIdentifier -string "$BUNDLE_ID" "$INFO_PLIST"
plutil -replace CFBundleShortVersionString -string "$APP_VERSION" "$INFO_PLIST"
plutil -replace CFBundleVersion -string "$BUILD_NUMBER" "$INFO_PLIST"
plutil -replace LSApplicationCategoryType -string "public.app-category.productivity" "$INFO_PLIST"
plutil -replace CFBundlePackageType -string "APPL" "$INFO_PLIST"
plutil -replace LSMinimumSystemVersion -string "$MACOSX_DEPLOYMENT_TARGET" "$INFO_PLIST"
plutil -replace CFBundleSupportedPlatforms -json '["MacOSX"]' "$INFO_PLIST"
plutil -replace ITSAppUsesNonExemptEncryption -bool false "$INFO_PLIST"
plutil -replace NSCameraUsageDescription -string "ATBCmder requires camera access to initialize the QtMultimedia framework used for local video file rendering and preview." "$INFO_PLIST"
plutil -replace NSMicrophoneUsageDescription -string "ATBCmder requires microphone access to initialize the QtMultimedia framework used for decoding and playing local audio tracks." "$INFO_PLIST"

# 4. Generate App Store Sandboxed Entitlements
ENTITLEMENTS_FILE="$(dirname "$APP_BUNDLE")/entitlements.store.plist"
cat <<EOF > "$ENTITLEMENTS_FILE"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>com.apple.security.app-sandbox</key>
    <true/>
    <key>com.apple.security.files.user-selected.read-write</key>
    <true/>
    <key>com.apple.security.files.bookmarks.app-scope</key>
    <true/>
    <key>com.apple.security.network.client</key>
    <true/>
    <key>com.apple.application-identifier</key>
    <string>${TEAM_ID}.${BUNDLE_ID}</string>
    <key>com.apple.developer.team-identifier</key>
    <string>${TEAM_ID}</string>
    <key>com.apple.security.cs.allow-unsigned-executable-memory</key>
    <true/>
    <key>com.apple.security.cs.disable-library-validation</key>
    <true/>
    <key>com.apple.security.cs.allow-jit</key>
    <true/>
</dict>
</plist>
EOF

HELPER_ENTITLEMENTS_FILE="$(dirname "$APP_BUNDLE")/entitlements.helper.plist"
cat <<EOF > "$HELPER_ENTITLEMENTS_FILE"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>com.apple.security.app-sandbox</key>
    <true/>
    <key>com.apple.security.inherit</key>
    <true/>
</dict>
</plist>
EOF

# 5. Patch itms-services in binary
PYTHON_BIN="${PYTHON_BIN:-python3}"
echo "🔍 Running binary itms-services patch..."
"$PYTHON_BIN" "$PROJECT_ROOT/scripts/patch_itms_services.py" "$APP_BUNDLE"

# 6. Normalize Permissions and Deep Code Sign
echo "🔐 Deep signing Universal application with App Store Developer certificate..."
/usr/bin/xattr -cr "$APP_BUNDLE"

find "$APP_BUNDLE" -type d -exec chmod 755 {} +
find "$APP_BUNDLE" -type f -exec chmod 644 {} +
find "$APP_BUNDLE/Contents/MacOS" -type f | while read -r filepath; do
    if file "$filepath" | grep -q "Mach-O"; then
        chmod 755 "$filepath"
    fi
done

if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
    find "$APP_BUNDLE/Contents/Resources/bin" -type f | while read -r filepath; do
        if file "$filepath" | grep -q "Mach-O"; then
            chmod 755 "$filepath"
        fi
    done
fi

find "$APP_BUNDLE" -name "Headers" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name "PrivateHeaders" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name ".keep_dir.txt" -delete 2>/dev/null || true
find "$APP_BUNDLE" -name "*.po" -delete 2>/dev/null || true
find "$APP_BUNDLE" -name "IconComposer*" -delete 2>/dev/null || true
rm -f "$APP_BUNDLE/Contents/MacOS"/libtesseract* "$APP_BUNDLE/Contents/MacOS"/libx265* "$APP_BUNDLE/Contents/MacOS"/libaom* "$APP_BUNDLE/Contents/MacOS"/libSvtAv1Enc* "$APP_BUNDLE/Contents/MacOS"/librav1e* "$APP_BUNDLE/Contents/MacOS"/libleptonica* 2>/dev/null || true

# Remove Contents/Resources/bin for App Store compliance (ITMS-90237 / ITMS-90296)
if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
    echo "   -> Removing Contents/Resources/bin for App Store compliance..."
    rm -rf "$APP_BUNDLE/Contents/Resources/bin"
fi

# Sign internal files from inside out
find "$APP_BUNDLE/Contents/MacOS" -type f | while read -r filepath; do
    if [[ "$filepath" != *"/$APP_NAME" ]] && [[ "$filepath" != *"/run_atbcmder" ]]; then
        if file "$filepath" | grep -q "Mach-O.*executable"; then
            echo "   -> Signing helper executable with sandbox entitlements: $(basename "$filepath")"
            codesign --force --sign "$APP_CERT_NAME" --options runtime --entitlements "$HELPER_ENTITLEMENTS_FILE" "$filepath"
        else
            codesign --force --sign "$APP_CERT_NAME" "$filepath"
        fi
    fi
done

if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
    find "$APP_BUNDLE/Contents/Resources/bin" -type f | while read -r filepath; do
        if file "$filepath" | grep -q "Mach-O.*executable"; then
            codesign --force --sign "$APP_CERT_NAME" --options runtime --entitlements "$HELPER_ENTITLEMENTS_FILE" "$filepath"
        else
            codesign --force --sign "$APP_CERT_NAME" "$filepath"
        fi
    done
fi

if [ -d "$APP_BUNDLE/Contents/Frameworks" ]; then
    find "$APP_BUNDLE/Contents/Frameworks" -name "*.framework" -type d | while read -r framework; do
        codesign --force --sign "$APP_CERT_NAME" "$framework"
    done
    find "$APP_BUNDLE/Contents/Frameworks" -name "*.dylib" -type f | while read -r dylib; do
        codesign --force --sign "$APP_CERT_NAME" "$dylib"
    done
fi

# Sign outer main bundle
codesign --force --verify --verbose --sign "$APP_CERT_NAME" --options runtime --entitlements "$ENTITLEMENTS_FILE" "$APP_BUNDLE"

codesign --verify --deep --strict --verbose=2 "$APP_BUNDLE"

# 7. Package into PKG
DIST_DIR="build/dist"
mkdir -p "$DIST_DIR"
PKG_PATH="${DIST_DIR}/ATBCmder-${APP_VERSION}-macos-${PKG_SUFFIX}.pkg"

echo "📦 Generating signed PKG: $PKG_PATH"
productbuild --component-compression auto --component "$APP_BUNDLE" /Applications --sign "$INSTALL_CERT_NAME" "$PKG_PATH"

if [ -f "$PKG_PATH" ]; then
    pkgutil --check-signature "$PKG_PATH"
    echo "🎉 Successfully built ${PKG_SUFFIX} PKG: $PKG_PATH"
else
    echo "❌ Error: Failed to create PKG at $PKG_PATH" >&2
    exit 1
fi
