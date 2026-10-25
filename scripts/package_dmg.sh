#!/bin/bash
# Package the App into a DMG for direct distribution

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"

APP_NAME="ATBCmder"
APP_PATH="$PROJECT_ROOT/build/${APP_NAME}.app"
DMG_PATH="$PROJECT_ROOT/build/${APP_NAME}.dmg"

ENTITLEMENTS="$PROJECT_ROOT/build/entitlements.dmg.plist"
if [ ! -f "$ENTITLEMENTS" ]; then
    ENTITLEMENTS="/tmp/entitlements.dmg.plist"
    cat <<EOF > "$ENTITLEMENTS"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>com.apple.security.cs.allow-unsigned-executable-memory</key>
    <true/>
    <key>com.apple.security.cs.disable-library-validation</key>
    <true/>
    <key>com.apple.security.cs.allow-jit</key>
    <true/>
</dict>
</plist>
EOF
fi

# NOTE: Replace this with your actual Developer ID certificate
DEV_ID_CERT="Developer ID Application: Your Name (TeamID)"

if [ ! -d "$APP_PATH" ]; then
    echo "Error: $APP_PATH does not exist. Run build_app_nuitka.sh first."
    exit 1
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
PACKAGE_METADATA=$("$PYTHON_BIN" "$PROJECT_ROOT/scripts/package_metadata.py" --bundle "$APP_PATH" --shell)
read -r APP_VERSION BUILD_NUMBER <<< "$PACKAGE_METADATA"
"$PYTHON_BIN" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --verify "$APP_PATH/Contents/MacOS/atbsys" --arch "${TARGET_ARCH:-$(uname -m)}"
/usr/bin/plutil -replace CFBundleVersion -string "$BUILD_NUMBER" "$APP_PATH/Contents/Info.plist"

echo "Signing application bundle with Developer ID..."
/usr/bin/xattr -cr "$APP_PATH"

# Remove Resources/bin if present to optimize bundle size
if [ -d "$APP_PATH/Contents/Resources/bin" ]; then
    echo "Removing Contents/Resources/bin for DMG bundle optimization..."
    rm -rf "$APP_PATH/Contents/Resources/bin"
fi

# Deep sign for DMG distribution (Hardened Runtime)
find "$APP_PATH/Contents/MacOS" -type f | while read -r filepath; do
    if [[ "$filepath" != *"/$APP_NAME" ]] && [[ "$filepath" != *"/run_atbcmder" ]]; then
        if file "$filepath" | grep -q "Mach-O.*executable"; then
            echo "Signing helper executable: $(basename "$filepath")"
            codesign --force --sign "$DEV_ID_CERT" --options runtime --entitlements "$ENTITLEMENTS" "$filepath"
        elif file "$filepath" | grep -q "Mach-O"; then
            codesign --force --sign "$DEV_ID_CERT" "$filepath"
        fi
    fi
done

if [ -d "$APP_PATH/Contents/Frameworks" ]; then
    find "$APP_PATH/Contents/Frameworks" -name "*.framework" -type d | while read -r framework; do
        codesign --force --sign "$DEV_ID_CERT" "$framework"
    done
    find "$APP_PATH/Contents/Frameworks" -name "*.dylib" -type f | while read -r dylib; do
        codesign --force --sign "$DEV_ID_CERT" "$dylib"
    done
fi

codesign --force --sign "$DEV_ID_CERT" --options runtime --entitlements "$ENTITLEMENTS" "$APP_PATH"

echo "Creating DMG..."
# Simple DMG creation using hdiutil
TMP_DIR=$(mktemp -d)
cp -a "$APP_PATH" "$TMP_DIR/"
ln -s /Applications "$TMP_DIR/Applications"

hdiutil create -volname "$APP_NAME" -srcfolder "$TMP_DIR" -ov -format UDZO "$DMG_PATH"
rm -rf "$TMP_DIR"

echo "Successfully packaged for Direct Distribution: $DMG_PATH"
