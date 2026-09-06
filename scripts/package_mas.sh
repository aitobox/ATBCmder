#!/bin/bash
# Package the App for the Mac App Store

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"

APP_NAME="ATBCmder"
APP_PATH="$PROJECT_ROOT/build/${APP_NAME}.app"
ENTITLEMENTS="$PROJECT_ROOT/scripts/entitlements.mas.plist"
PKG_PATH="$PROJECT_ROOT/build/${APP_NAME}.pkg"

# NOTE: Replace these with your actual Apple Developer certificate names
APP_CERT="3rd Party Mac Developer Application: Your Name (TeamID)"
INSTALLER_CERT="3rd Party Mac Developer Installer: Your Name (TeamID)"

if [ ! -d "$APP_PATH" ]; then
    echo "Error: $APP_PATH does not exist. Run build_app_nuitka.sh first."
    exit 1
fi

echo "Signing application bundle with App Store certificate..."
/usr/bin/xattr -cr "$APP_PATH"
# Sign inner binaries and frameworks
find "$APP_PATH" -type f -name "*.dylib" -o -name "*.so" | xargs -I {} codesign --force --sign "$APP_CERT" --options runtime --entitlements "$ENTITLEMENTS" {}

# Sign the main app bundle
codesign --force --sign "$APP_CERT" --options runtime --entitlements "$ENTITLEMENTS" "$APP_PATH"

echo "Building installer package..."
productbuild --component "$APP_PATH" /Applications --sign "$INSTALLER_CERT" "$PKG_PATH"

echo "Successfully packaged for Mac App Store: $PKG_PATH"
