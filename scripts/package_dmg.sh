#!/bin/bash
# Package the App into a DMG for direct distribution

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"

APP_NAME="ATBCmder"
APP_PATH="$PROJECT_ROOT/build/${APP_NAME}.app"
DMG_PATH="$PROJECT_ROOT/build/${APP_NAME}.dmg"

# NOTE: Replace this with your actual Developer ID certificate
DEV_ID_CERT="Developer ID Application: Your Name (TeamID)"

if [ ! -d "$APP_PATH" ]; then
    echo "Error: $APP_PATH does not exist. Run build_app_nuitka.sh first."
    exit 1
fi

echo "Signing application bundle with Developer ID..."
/usr/bin/xattr -cr "$APP_PATH"
# Deep sign for DMG distribution (Hardened Runtime but no strict MAS sandbox)
find "$APP_PATH" -type f -name "*.dylib" -o -name "*.so" | xargs -I {} codesign --force --sign "$DEV_ID_CERT" --options runtime {}
codesign --force --sign "$DEV_ID_CERT" --options runtime "$APP_PATH"

echo "Creating DMG..."
# Simple DMG creation using hdiutil
TMP_DIR=$(mktemp -d)
cp -a "$APP_PATH" "$TMP_DIR/"
ln -s /Applications "$TMP_DIR/Applications"

hdiutil create -volname "$APP_NAME" -srcfolder "$TMP_DIR" -ov -format UDZO "$DMG_PATH"
rm -rf "$TMP_DIR"

echo "Successfully packaged for Direct Distribution: $DMG_PATH"
