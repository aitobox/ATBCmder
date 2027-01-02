#!/usr/bin/env bash
# scripts/ci/build_target.sh: CI target builder for DMG and App Store bundles
set -eo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$PROJECT_ROOT"

TYPE="${1:-}"
TARGET_ARCH="${2:-}"

print_usage() {
    echo "Usage: $0 <dmg|store> <arm64|x86_64>" >&2
}

if [ -z "$TYPE" ] || [ -z "$TARGET_ARCH" ]; then
    print_usage
    exit 1
fi

case "$TYPE" in
    dmg|store) ;;
    *)
        echo "❌ Error: Invalid build type '$TYPE'. Must be 'dmg' or 'store'." >&2
        exit 1
        ;;
esac

case "$TARGET_ARCH" in
    arm64|aarch64)
        TARGET_ARCH="arm64"
        ;;
    x86_64|amd64|intel)
        TARGET_ARCH="x86_64"
        ;;
    *)
        echo "❌ Error: Invalid architecture '$TARGET_ARCH'. Must be 'arm64' or 'x86_64'." >&2
        exit 1
        ;;
esac

# ==========================================
# 1. Configuration & Metadata
# ==========================================
APP_NAME="ATBCmder"
BUNDLE_ID="com.aitobox.atbcmder"
ENTRY_POINT="run_atbcmder.py"
ICON_PATH="resource/AppIcon.icns"
TEAM_ID="${APPLE_TEAM_ID:-WC7C59Q92T}"
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"

PYTHON_BIN="${PYTHON_BIN:-python3}"
PACKAGE_METADATA=$("$PYTHON_BIN" "$PROJECT_ROOT/scripts/package_metadata.py" --check-runtime --shell)
read -r APP_VERSION BUILD_NUMBER <<< "$PACKAGE_METADATA"

echo "=========================================="
echo "🚀 Building ATBCmder"
echo "   Type:         $TYPE"
echo "   Arch:         $TARGET_ARCH"
echo "   Version:      $APP_VERSION (Build $BUILD_NUMBER)"
echo "   Team ID:      $TEAM_ID"
echo "   MinOS:        $MACOSX_DEPLOYMENT_TARGET"
echo "=========================================="

# Python executable
PYTHON_BIN="${PYTHON_BIN:-python3}"

# Note: Do not mutate host Python stdlib (urllib/parse.py) in-place;
# post-build scripts/patch_itms_services.py patches the built .app bundle safely.

# The committed AppIcon.icns is the single source of truth (#184): never
# regenerate it from the PNG artwork, which is a different design.
if [ ! -f "$ICON_PATH" ]; then
    echo "❌ Error: $ICON_PATH not found. Restore it from git; do not regenerate it." >&2
    exit 1
fi

OUTPUT_DIR="$PROJECT_ROOT/build/${TARGET_ARCH}_${TYPE}"
APP_BUNDLE="${OUTPUT_DIR}/${APP_NAME}.app"
DIST_DIR="$PROJECT_ROOT/build/dist"
mkdir -p "$OUTPUT_DIR" "$DIST_DIR"

# ==========================================
# 3. Nuitka Compilation Stage
# ==========================================
# Ensure AppKit is linked into the main executable so dyld registers with LaunchServices
# at process startup. This prevents App Sandbox from aborting in _RegisterApplication
# when NSApplication is initialized later via dlopen in Qt/PySide6.
export LDFLAGS="${LDFLAGS:-} -Wl,-needed_framework,AppKit"

NUITKA_EXTRA_ARGS=()
if [ "${BUILD_WEBENGINE:-0}" = "0" ]; then
    NUITKA_EXTRA_ARGS+=(
        "--nofollow-import-to=PySide6.QtWebEngineWidgets"
        "--nofollow-import-to=PySide6.QtWebEngineCore"
        "--nofollow-import-to=PySide6.QtQml"
        "--nofollow-import-to=PySide6.QtQuick"
        "--nofollow-import-to=PySide6.QtQuickWidgets"
    )
fi

if [ -n "${NUITKA_JOBS:-}" ]; then
    NUITKA_EXTRA_ARGS+=( "--jobs=$NUITKA_JOBS" )
fi

if [ "$TYPE" = "store" ]; then
    NUITKA_EXTRA_ARGS+=(
        "--macos-disable-console"
        "--nofollow-import-to=atbcmder.core.upgrade_manager"
        "--nofollow-import-to=atbcmder.ui.upgrade_dialog"
    )
fi

"${PYTHON_BIN:-python3}" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --check --arch "${TARGET_ARCH:-$(uname -m)}"

"$PYTHON_BIN" "$PROJECT_ROOT/scripts/check_cloud_dependencies.py" --install

# ATBOffice: only the Latin fonts (and their license) that stand in for Calibri, Cambria and Times New Roman.
# Never use --include-package-data=atboffice: it adds 70 MB of CJK fonts, dictionaries and catalogs.
OFFICE_FONT_DIR=$("$PYTHON_BIN" -c "import importlib.util as u, sys; m = [x for x in ('atboffice.embed', 'msoffcrypto', 'olefile') if u.find_spec(x) is None]; sys.exit('❌ Error: missing Office build dependencies: ' + ', '.join(m) + '. Run pip install -e . first.') if m else print(u.find_spec('atboffice').submodule_search_locations[0] + '/resources/fonts')")
# The "*.tests" exclusions below spare names starting with "at": ATBOffice computes T.TEST and
# others in a module named "tests", and Nuitka lets an exclusion win over any inclusion.
OFFICE_ARGS=()
for font in "$OFFICE_FONT_DIR"/*.ttf "$OFFICE_FONT_DIR/OFL.txt"; do
    [ -f "$font" ] || { echo "❌ Error: $font is missing." >&2; exit 1; }
    OFFICE_ARGS+=( "--include-data-files=$font=atboffice/resources/fonts/$(basename "$font")" )
done

PYTHONPATH=src "$PYTHON_BIN" -m nuitka \
    --standalone \
    --lto="${NUITKA_LTO:-no}" \
    --macos-create-app-bundle \
    --macos-app-icon="$ICON_PATH" \
    --macos-app-name="$APP_NAME" \
    --macos-app-version="$APP_VERSION" \
    --macos-target-arch="$TARGET_ARCH" \
    --enable-plugin=pyside6 \
    --include-qt-plugins=sensible,multimedia \
    --noinclude-qt-translations \
    --include-package=atbcmder \
    --include-package-data=atbcmder \
    --include-package-data=pypinyin \
    --include-package-data=docx \
    --include-package-data=pptx \
    --include-package=fsspec \
    --include-package=paramiko \
    --include-package=webdav3 \
    --include-package=dropbox \
    --include-package=stone \
    --include-package=googleapiclient \
    --include-package=google.auth \
    --include-package=google_auth_oauthlib \
    --include-package=google_auth_httplib2 \
    --include-package-data=googleapiclient \
    --include-package=keyring \
    --include-package=pynput \
    --include-package=send2trash \
    --include-package=numpy \
    --include-package=PIL \
    --include-package=chardet \
    --include-package=psutil \
    --include-package=py7zr \
    --include-package=pyzipper \
    --include-package=markdown \
    --include-package=markdown_it \
    --include-package=mdit_py_plugins \
    --include-package=mdurl \
    --include-package=python_calamine \
    --include-package=msgspec \
    --include-package=zstandard \
    --include-package=lz4 \
    --include-package=msgpack \
    --include-package=cbor2 \
    --include-package=docutils \
    --include-package=psd_tools \
    --include-package=pygments \
    --include-package=mutagen \
    --include-package=yaml \
    --include-package=docx \
    --include-package=pptx \
    --include-package=openpyxl \
    --include-package=xlrd \
    --include-package=defusedxml \
    --include-package=atboffice.embed \
    --include-package=msoffcrypto \
    --include-package=olefile \
    --include-package=AppKit \
    --include-data-dir=src/atbcmder/resources=atbcmder/resources \
    --include-data-dir=src/atbcmder/locale=atbcmder/locale \
    --include-data-dir=resource=resource \
    --nofollow-import-to="[!a]*.tests" \
    --nofollow-import-to="a[!t]*.tests" \
    --nofollow-import-to="[!a]*.testing" \
    --nofollow-import-to="a[!t]*.testing" \
    --nofollow-import-to=numpy.tests \
    --nofollow-import-to=numpy.typing.tests \
    --nofollow-import-to=fsspec.tests \
    --nofollow-import-to=fitz \
    --nofollow-import-to=pymupdf \
    --nofollow-import-to=pytest \
    --nofollow-import-to=cv2 \
    --nofollow-import-to=invoke \
    --nofollow-import-to=jinja2 \
    --nofollow-import-to=smbclient \
    --nofollow-import-to=smbprotocol \
    --nofollow-import-to=spnego \
    --nofollow-import-to=PySide6.Qt3DCore \
    --nofollow-import-to=PySide6.Qt3DRender \
    --nofollow-import-to=PySide6.QtCharts \
    --nofollow-import-to=PySide6.QtDesigner \
    --nofollow-import-to=PySide6.QtSql \
    --nofollow-import-to=PySide6.QtTest \
    --nofollow-import-to=tkinter \
    --nofollow-import-to=_tkinter \
    --nofollow-import-to=PIL.ImageTk \
    --nofollow-import-to=PIL._tkinter_finder \
    --nofollow-import-to=hypothesis \
    --nofollow-import-to=ruff \
    --nofollow-import-to=pyright \
    --nofollow-import-to=atboffice.mcp \
    --nofollow-import-to=atboffice.ui.shell \
    --nofollow-import-to=atboffice.ui.dialogs \
    --nofollow-import-to=atboffice.ui.panes \
    --nofollow-import-to=atboffice.core.updater \
    --nofollow-import-to=atboffice.modules.writer.dialogs \
    --nofollow-import-to=atboffice.modules.writer.panes \
    --nofollow-import-to=atboffice.modules.spreadsheet.dialogs \
    --nofollow-import-to=atboffice.modules.spreadsheet.panes \
    --nofollow-import-to=atboffice.modules.presentation.dialogs \
    --nofollow-import-to=atboffice.modules.presentation.panes \
    --nofollow-import-to=mcp \
    --nofollow-import-to=uvicorn \
    --nofollow-import-to=starlette \
    --nofollow-import-to=pydantic \
    --nofollow-import-to=pydantic_core \
    --nofollow-import-to=rpds \
    --output-dir="$OUTPUT_DIR" \
    --assume-yes-for-downloads \
    "${OFFICE_ARGS[@]}" \
    "${NUITKA_EXTRA_ARGS[@]}" \
    "$ENTRY_POINT"

if [ -d "$OUTPUT_DIR/run_atbcmder.app" ]; then
    rm -rf "$APP_BUNDLE"
    mv "$OUTPUT_DIR/run_atbcmder.app" "$APP_BUNDLE"
fi

# Clean redundant non-runtime assets from bundle
bash "$PROJECT_ROOT/scripts/prune_bundle.sh" "$APP_BUNDLE"
mkdir -p "$APP_BUNDLE/Contents/Resources"
cp -f "$PROJECT_ROOT/$ICON_PATH" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
if ! cmp -s "$PROJECT_ROOT/$ICON_PATH" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"; then
    echo "❌ Error: bundled Contents/Resources/AppIcon.icns does not match $ICON_PATH." >&2
    exit 1
fi
plutil -replace CFBundleIconFile -string "AppIcon.icns" "$APP_BUNDLE/Contents/Info.plist"

# Inject native ATBLicenseKit dylib into Contents/Frameworks
echo "🔨 Injecting ATBLicenseKit.dylib into $APP_BUNDLE/Contents/Frameworks..."
SWIFT_DYLIB="$PROJECT_ROOT/swift/build/libATBLicenseKit.dylib"
# Check: rebuild if dylib missing OR if it doesn't contain the required TARGET_ARCH.
# A stale single-arch dylib from a previous build would otherwise be silently
# injected into the bundle for the wrong architecture.
_needs_build=0
if [ ! -f "$SWIFT_DYLIB" ]; then
    _needs_build=1
elif ! lipo -info "$SWIFT_DYLIB" 2>/dev/null | grep -q "$TARGET_ARCH"; then
    echo "   -> Swift dylib exists but is missing $TARGET_ARCH — rebuilding..."
    _needs_build=1
fi
if [ "$_needs_build" -eq 1 ]; then
    echo "   -> Building ATBLicenseKit Swift dylib ($TARGET_ARCH)..."
    (cd "$PROJECT_ROOT/swift" && bash build.sh "$TARGET_ARCH")
fi
mkdir -p "$APP_BUNDLE/Contents/Frameworks"
if [ -f "$SWIFT_DYLIB" ]; then
    _dylib_info="$(lipo -info "$SWIFT_DYLIB" 2>/dev/null)"
    if echo "$_dylib_info" | grep -q "$TARGET_ARCH"; then
        # Fat (universal) binary: extract only the needed slice with lipo -thin.
        # Non-fat single-arch binary: lipo -thin would fail; cp -a directly.
        if echo "$_dylib_info" | grep -q "^Architectures in the fat file:"; then
            lipo "$SWIFT_DYLIB" -thin "$TARGET_ARCH" -output "$APP_BUNDLE/Contents/Frameworks/libATBLicenseKit.dylib"
        else
            cp -a "$SWIFT_DYLIB" "$APP_BUNDLE/Contents/Frameworks/libATBLicenseKit.dylib"
        fi
    else
        echo "❌ Error: $SWIFT_DYLIB still missing $TARGET_ARCH after rebuild!" >&2
        exit 1
    fi
    chmod 755 "$APP_BUNDLE/Contents/Frameworks/libATBLicenseKit.dylib"
    echo "   -> Injected libATBLicenseKit.dylib ($TARGET_ARCH) successfully."
else
    echo "❌ Error: $SWIFT_DYLIB not found after build!" >&2
    exit 1
fi

# Inject atbsys bridge binary (and compat mole-bridge symlink)
echo "🔨 Building and injecting atbsys bridge (${TARGET_ARCH})..."
mkdir -p "$APP_BUNDLE/Contents/Resources/bin"
mkdir -p "$APP_BUNDLE/Contents/MacOS"

ATBSYS_BIN="$APP_BUNDLE/Contents/Resources/bin/atbsys"

"${PYTHON_BIN:-python3}" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --arch "$TARGET_ARCH" --output "$ATBSYS_BIN"

if [ ! -f "$ATBSYS_BIN" ]; then
    echo "❌ Error: atbsys binary not found at $ATBSYS_BIN" >&2
    exit 1
fi
chmod 755 "$ATBSYS_BIN"
cp -a "$ATBSYS_BIN" "$APP_BUNDLE/Contents/MacOS/atbsys"
chmod 755 "$APP_BUNDLE/Contents/MacOS/atbsys"
ln -sf atbsys "$APP_BUNDLE/Contents/Resources/bin/mole-bridge"
ln -sf atbsys "$APP_BUNDLE/Contents/MacOS/mole-bridge"
echo "   -> Injected atbsys (and mole-bridge symlink) into Contents/Resources/bin and Contents/MacOS successfully."

# ==========================================
# 3.8. Post-build: 自动化包完整性自检 (Smoke Test)
# ==========================================
CAN_RUN_SMOKE=0
if [ "$TARGET_ARCH" = "$(uname -m)" ]; then
    CAN_RUN_SMOKE=1
elif [ "$(uname -m)" = "arm64" ] && [ "$TARGET_ARCH" = "x86_64" ] && arch -x86_64 /usr/bin/true 2>/dev/null; then
    CAN_RUN_SMOKE=1
fi

if [ "$CAN_RUN_SMOKE" = "1" ]; then
    echo "🧪 Running bundle integrity smoke test..."
    "$APP_BUNDLE/Contents/MacOS/run_atbcmder" --smoke-test || {
        echo "❌ Error: App bundle smoke test failed! Critical modules are missing." >&2
        exit 1
    }
else
    echo "⚠️ Skipping smoke test: cross-compiling $TARGET_ARCH on $(uname -m) without execution capability."
fi

# ==========================================
# 4. Packaging & Distribution
# ==========================================
if [ "$TYPE" = "store" ]; then
    # Remove Contents/Resources/bin for App Store compliance (ITMS-90237 / ITMS-90296)
    if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
        echo "   -> Removing Contents/Resources/bin for App Store compliance..."
        rm -rf "$APP_BUNDLE/Contents/Resources/bin"
    fi
    echo "📦 Packaging intermediate App Store bundle for universal merge..."
    TAR_PATH="${DIST_DIR}/store-${TARGET_ARCH}-app.tar.gz"
    tar -czf "$TAR_PATH" -C "$OUTPUT_DIR" "${APP_NAME}.app"
    echo "✅ Intermediate bundle created at: $TAR_PATH"
    exit 0
fi

# ==========================================
# 5. DMG Post-Build, Signing & Notarization
# ==========================================
echo "🔧 Configuring metadata and Hardened Runtime entitlements for DMG..."

mkdir -p "$APP_BUNDLE/Contents/Resources"
cat <<EOF > "$APP_BUNDLE/Contents/Resources/qt.conf"
[Paths]
Prefix = ../MacOS
Plugins = PySide6/qt-plugins
Imports = PySide6
Qml2Imports = PySide6/qml
EOF

INFO_PLIST="$APP_BUNDLE/Contents/Info.plist"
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

ENTITLEMENTS_FILE="${OUTPUT_DIR}/entitlements.dmg.plist"
cat <<EOF > "$ENTITLEMENTS_FILE"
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

echo "🔍 Running binary itms-services patch..."
"$PYTHON_BIN" "$PROJECT_ROOT/scripts/patch_itms_services.py" "$APP_BUNDLE"


# Resolve Developer ID certificate
if [ "${SKIP_SIGNING:-false}" = "true" ]; then
    echo "⚠️  SKIP_SIGNING=true: skipping Keychain lookup and using ad-hoc signing (-)."
    DEV_ID_CERT="-"
else
    DEV_ID_CERT=$(security find-identity -v -p codesigning 2>/dev/null | grep "Developer ID Application:" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "")
    if [ -z "$DEV_ID_CERT" ]; then
        DEV_ID_CERT=$(security find-identity -v -p codesigning 2>/dev/null | grep "${TEAM_ID}" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || echo "-")
    fi
    if [ -z "$DEV_ID_CERT" ]; then
        DEV_ID_CERT="-"
    fi
fi

echo "🔐 Signing identity: $DEV_ID_CERT"

/usr/bin/xattr -cr "$APP_BUNDLE"
find "$APP_BUNDLE/Contents/MacOS" -type f | while read -r filepath; do
    if ! file "$filepath" | grep -q "Mach-O"; then
        chmod -x "$filepath"
    fi
done
if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
    find "$APP_BUNDLE/Contents/Resources/bin" -type f | while read -r filepath; do
        if file "$filepath" | grep -q "Mach-O"; then
            chmod 755 "$filepath"
        fi
    done
fi

# Clean up duplicate Resources/bin to eliminate 15MB redundancy in DMG bundle
if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
    echo "   -> Removing redundant Contents/Resources/bin for DMG bundle optimization..."
    rm -rf "$APP_BUNDLE/Contents/Resources/bin"
fi

sign_file_with_retry() {
    local filepath="$1"
    local use_timestamp="$2"
    shift 2
    local max_retries=5
    local attempt=1
    
    while [ $attempt -le $max_retries ]; do
        if [ "$DEV_ID_CERT" != "-" ] && [ "$use_timestamp" = "yes" ]; then
            if codesign --force --timestamp --sign "$DEV_ID_CERT" "$@" "$filepath" 2>/dev/null; then
                return 0
            fi
        else
            if codesign --force --timestamp=none --sign "$DEV_ID_CERT" "$@" "$filepath" 2>/dev/null; then
                return 0
            fi
        fi
        sleep 2
        ((attempt++))
    done
    echo "❌ Failed to sign $filepath after $max_retries attempts." >&2
    exit 1
}

echo "   -> Signing internal libraries and helper executables..."
find "$APP_BUNDLE/Contents/MacOS" -type f | while read -r filepath; do
    if [[ "$filepath" != *"/$APP_NAME" ]] && [[ "$filepath" != *"/run_atbcmder" ]]; then
        if file "$filepath" | grep -q "Mach-O.*executable"; then
            echo "      -> Signing helper executable with Hardened Runtime & entitlements: $(basename "$filepath")"
            sign_file_with_retry "$filepath" "yes" --options runtime --entitlements "$ENTITLEMENTS_FILE"
        elif file "$filepath" | grep -q "Mach-O"; then
            sign_file_with_retry "$filepath" "yes"
        else
            sign_file_with_retry "$filepath" "no"
        fi
    fi
done

if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
    echo "   -> Signing resource binaries..."
    find "$APP_BUNDLE/Contents/Resources/bin" -type f | while read -r filepath; do
        if file "$filepath" | grep -q "Mach-O.*executable"; then
            sign_file_with_retry "$filepath" "yes" --options runtime --entitlements "$ENTITLEMENTS_FILE"
        elif file "$filepath" | grep -q "Mach-O"; then
            sign_file_with_retry "$filepath" "yes"
        else
            sign_file_with_retry "$filepath" "no"
        fi
    done
fi

if [ -d "$APP_BUNDLE/Contents/Frameworks" ]; then
    find "$APP_BUNDLE/Contents/Frameworks" -name "*.framework" -type d | while read -r framework; do
        sign_file_with_retry "$framework" "yes"
    done
    find "$APP_BUNDLE/Contents/Frameworks" -name "*.dylib" -type f | while read -r dylib; do
        sign_file_with_retry "$dylib" "yes"
    done
fi

echo "   -> Signing main application bundle..."
sign_file_with_retry "$APP_BUNDLE" "yes" --options runtime --entitlements "$ENTITLEMENTS_FILE"

# Create DMG
DMG_PATH="${DIST_DIR}/ATBCmder-${APP_VERSION}-macos-${TARGET_ARCH}.dmg"
echo "📦 Packaging signed App into DMG: $DMG_PATH"

TMP_DIR=$(mktemp -d /tmp/dmg_build.XXXXXX)
trap 'rm -rf "$TMP_DIR"' EXIT INT TERM
cp -a "$APP_BUNDLE" "$TMP_DIR/"
ln -s /Applications "$TMP_DIR/Applications"

rm -f "$DMG_PATH"
hdiutil create -volname "$APP_NAME" -srcfolder "$TMP_DIR" -ov -format ULMO "$DMG_PATH"
rm -rf "$TMP_DIR"
trap - EXIT INT TERM

echo "   -> Signing DMG image..."
sign_file_with_retry "$DMG_PATH" "yes"

# Notarization
if [ "$DEV_ID_CERT" = "-" ]; then
    echo "⚠️  Ad-hoc signing (-) cannot be notarized. Skipping notarization."
elif [ -n "${APPLE_ID:-}" ] && [ -n "${APPLE_PASSWORD:-}" ]; then
    echo "🌐 Submitting DMG to Apple Notary Service..."
    set +e
    NOTARY_OUTPUT=$(xcrun notarytool submit "$DMG_PATH" \
        --apple-id "$APPLE_ID" \
        --password "$APPLE_PASSWORD" \
        --team-id "$TEAM_ID" \
        --wait 2>&1)
    NOTARY_EXIT_CODE=$?
    set -e

    echo "$NOTARY_OUTPUT"

    if [ $NOTARY_EXIT_CODE -eq 0 ] && echo "$NOTARY_OUTPUT" | grep -q "status: Accepted"; then
        echo "   -> Stapling notarization ticket to DMG..."
        xcrun stapler staple "$DMG_PATH"
        echo "✅ Notarization complete and ticket stapled!"
    else
        echo "⚠️  Notarization failed or returned non-accepted status."
    fi
else
    echo "⚠️  Apple ID credentials not provided. Skipping notarization."
fi

echo "🎉 Successfully built DMG: $DMG_PATH"
