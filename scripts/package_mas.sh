#!/bin/bash
# Package the App for the Mac App Store

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"

APP_NAME="ATBCmder"
APP_PATH="$PROJECT_ROOT/build/${APP_NAME}.app"
ENTITLEMENTS="$PROJECT_ROOT/scripts/entitlements.mas.plist"
HELPER_ENTITLEMENTS="$PROJECT_ROOT/scripts/entitlements.helper.plist"
PKG_PATH="$PROJECT_ROOT/build/${APP_NAME}.pkg"

# NOTE: Replace these with your actual Apple Developer certificate names
APP_CERT="3rd Party Mac Developer Application: Your Name (TeamID)"
INSTALLER_CERT="3rd Party Mac Developer Installer: Your Name (TeamID)"

if [ ! -d "$APP_PATH" ]; then
    echo "Error: $APP_PATH does not exist. Run build_app_nuitka.sh first."
    exit 1
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
PACKAGE_METADATA=$("$PYTHON_BIN" "$PROJECT_ROOT/scripts/package_metadata.py" --bundle "$APP_PATH" --shell)
read -r APP_VERSION BUILD_NUMBER <<< "$PACKAGE_METADATA"
"$PYTHON_BIN" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --verify "$APP_PATH/Contents/MacOS/atbsys" --arch "${TARGET_ARCH:-$(uname -m)}"
/usr/bin/plutil -replace CFBundleVersion -string "$BUILD_NUMBER" "$APP_PATH/Contents/Info.plist"

echo "Signing application bundle with App Store certificate..."
/usr/bin/xattr -cr "$APP_PATH"

# Remove Resources/bin if present
if [ -d "$APP_PATH/Contents/Resources/bin" ]; then
    echo "Removing Contents/Resources/bin for App Store compliance..."
    rm -rf "$APP_PATH/Contents/Resources/bin"
fi

# Sign inner executables and libraries
find "$APP_PATH/Contents/MacOS" -type f | while read -r filepath; do
    if [[ "$filepath" != *"/$APP_NAME" ]] && [[ "$filepath" != *"/run_atbcmder" ]]; then
        if file "$filepath" | grep -q "Mach-O.*executable"; then
            echo "Signing helper executable: $(basename "$filepath")"
            codesign --force --sign "$APP_CERT" --options runtime --entitlements "$HELPER_ENTITLEMENTS" "$filepath"
        else
            codesign --force --sign "$APP_CERT" "$filepath"
        fi
    fi
done

if [ -d "$APP_PATH/Contents/Frameworks" ]; then
    find "$APP_PATH/Contents/Frameworks" -name "*.framework" -type d | while read -r framework; do
        codesign --force --sign "$APP_CERT" "$framework"
    done
    find "$APP_PATH/Contents/Frameworks" -name "*.dylib" -type f | while read -r dylib; do
        codesign --force --sign "$APP_CERT" "$dylib"
    done
fi

# Sign the main app bundle
codesign --force --sign "$APP_CERT" --options runtime --entitlements "$ENTITLEMENTS" "$APP_PATH"

echo "Building installer package..."
productbuild --component-compression auto --component "$APP_PATH" /Applications --sign "$INSTALLER_CERT" "$PKG_PATH"

echo "Successfully packaged for Mac App Store: $PKG_PATH"
