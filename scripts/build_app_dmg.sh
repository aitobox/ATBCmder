#!/bin/bash
# Build ATBCmder into a signed .app and .dmg for Direct Distribution (Non-App-Store)

set -eo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"

DEFAULT_NOTARY_PROFILE="ATBCmder-Build-IMG-profile"
NOTARY_PROFILE="${NOTARY_PROFILE:-}"

# ==========================================
# 1. Configuration & Variable Setup
# ==========================================
APP_NAME="ATBCmder"
BUNDLE_ID="com.aitobox.atbcmder"
APP_VERSION="4.2.0"
ENTRY_POINT="run_atbcmder.py"
ICON_PATH="resource/AppIcon.icns"
TEAM_ID="WC7C59Q92T"

# Code signing certificate for Direct Distribution (Developer ID Application)
DEFAULT_DEV_ID_CERT="Developer ID Application: Shanghai Tianzhi Cloud Information Technology Co., LTD (${TEAM_ID})"
if [ -n "${DEV_ID_CERT:-}" ]; then
    DEV_ID_CERT_EXPLICIT=1
else
    DEV_ID_CERT_EXPLICIT=0
fi
DEV_ID_CERT="${DEV_ID_CERT:-$DEFAULT_DEV_ID_CERT}"

resolve_signing_identity() {
    local target_cert="$1"
    if [ "$target_cert" = "-" ]; then
        echo "-"
        return
    fi

    # 1. Check if exact specified certificate is in Keychain
    if security find-identity -v -p codesigning 2>/dev/null | grep -F -- "$target_cert" >/dev/null 2>&1; then
        echo "$target_cert"
        return
    fi

    # 2. Try to find Developer ID Application certificate
    local found_cert
    found_cert=$(security find-identity -v -p codesigning 2>/dev/null | grep "Developer ID Application:" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || true)
    if [ -n "$found_cert" ]; then
        echo "$found_cert"
        return
    fi

    # 3. Try to find 3rd Party Mac Developer Application certificate (App Store Dev cert)
    found_cert=$(security find-identity -v -p codesigning 2>/dev/null | grep "3rd Party Mac Developer Application:" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || true)
    if [ -n "$found_cert" ]; then
        echo "$found_cert"
        return
    fi

    # 4. Try to find Apple Development / Distribution certificate
    found_cert=$(security find-identity -v -p codesigning 2>/dev/null | grep -E "Apple Development:|Apple Distribution:" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || true)
    if [ -n "$found_cert" ]; then
        echo "$found_cert"
        return
    fi

    # 5. Try to find any certificate matching Team ID or Company Name
    found_cert=$(security find-identity -v -p codesigning 2>/dev/null | grep -E "${TEAM_ID}|Shanghai Tianzhi Cloud" | head -n 1 | sed -E 's/.*"([^"]+)".*/\1/' || true)
    if [ -n "$found_cert" ]; then
        echo "$found_cert"
        return
    fi

    # Fallback to exact default cert string if user forces it, else "-"
    if [ "${DEV_ID_CERT_EXPLICIT:-0}" = "1" ]; then
        echo "$target_cert"
    else
        echo "-"
    fi
}

parse_arch() {
    local input_arch="$1"
    if [ -z "$input_arch" ]; then
        input_arch=$(uname -m)
    fi
    case "$input_arch" in
        arm64|aarch64)
            echo "arm64"
            ;;
        x86_64|amd64|intel)
            echo "x86_64"
            ;;
        all)
            echo "all"
            ;;
        *)
            echo "Unknown architecture: $input_arch" >&2
            exit 1
            ;;
    esac
}

TARGET_ARCH_MODE=$(parse_arch "${1:-${CLI_ARCH:-}}")

# Note: Never mutate the host Python stdlib (urllib/parse.py) in-place.
# Post-build `scripts/patch_itms_services.py` patches the bundled .app safely.
VENV_PYTHON="$PROJECT_ROOT/.atb_env/bin/python"
if [ ! -f "$VENV_PYTHON" ]; then
    echo "   ⚠️  Warning: virtualenv not found at $VENV_PYTHON, falling back to system python3."
    VENV_PYTHON="python3"
fi

build_single_arch() {
    local TARGET_ARCH="$1"
    echo "=========================================="
    echo "🚀 Starting DMG build for architecture: ${TARGET_ARCH}"
    echo "=========================================="

    local SIGN_IDENTITY
    SIGN_IDENTITY=$(resolve_signing_identity "$DEV_ID_CERT")
    if [ "$SIGN_IDENTITY" = "-" ]; then
        echo "⚠️  No Developer ID certificate found in Keychain."
        echo "   Falling back to Ad-hoc signing (-)..."
        echo "   (To produce official distribution builds, install your Developer ID certificate into macOS Keychain)"
    else
        echo "🔐 Using signing identity: $SIGN_IDENTITY"
    fi

    local ARCH_OUTPUT_DIR="$PROJECT_ROOT/build/${TARGET_ARCH}"
    local APP_BUNDLE="${ARCH_OUTPUT_DIR}/${APP_NAME}.app"

    rm -rf "$ARCH_OUTPUT_DIR"
    mkdir -p "$ARCH_OUTPUT_DIR"

    # The committed AppIcon.icns is the single source of truth (#184): never
    # regenerate it from the PNG artwork, which is a different design.
    if [ ! -f "$ICON_PATH" ]; then
        echo "❌ Error: $ICON_PATH not found. Restore it from git; do not regenerate it." >&2
        exit 1
    fi

    # ==========================================
    # 2. Nuitka Compilation Stage
    # ==========================================
    echo "🛠️  [1/5] Compiling $APP_NAME (${TARGET_ARCH}) using Nuitka..."

    # Prepare optional Nuitka arguments for EPUB support (default: lightweight without WebEngine)
    BUILD_WEBENGINE="${BUILD_WEBENGINE:-0}"
    EPUB_ARGS=()
    if [ "$BUILD_WEBENGINE" = "0" ]; then
        echo "   -> Excluding PySide6.QtWebEngine* to build a lightweight DMG (saves ~120MB package & ~100MB RAM)..."
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineWidgets" )
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineCore" )
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtQml" )
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtQuick" )
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtQuickWidgets" )
    fi

    # Parallel compiler jobs control
    EXTRA_BUILD_ARGS=()
    if [ -n "${NUITKA_JOBS:-}" ]; then
        EXTRA_BUILD_ARGS+=( "--jobs=$NUITKA_JOBS" )
    fi
    export LDFLAGS="${LDFLAGS:-} -Wl,-needed_framework,AppKit"
    PACKAGE_METADATA=$("$VENV_PYTHON" "$PROJECT_ROOT/scripts/package_metadata.py" --check-runtime --shell)
    read -r APP_VERSION BUILD_NUMBER <<< "$PACKAGE_METADATA"
    local DMG_PATH="$PROJECT_ROOT/build/${APP_NAME}-${APP_VERSION}-macos-${TARGET_ARCH}.dmg"
    "${PYTHON_BIN:-python3}" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --check --arch "${TARGET_ARCH:-$(uname -m)}"

    "$VENV_PYTHON" "$PROJECT_ROOT/scripts/check_cloud_dependencies.py" --install

    # ATBOffice: only the Latin fonts (and their license) that stand in for Calibri, Cambria and Times New Roman.
    # Never use --include-package-data=atboffice: it adds 70 MB of CJK fonts, dictionaries and catalogs.
    OFFICE_FONT_DIR=$("$VENV_PYTHON" -c "import importlib.util as u, sys; m = [x for x in ('atboffice.embed', 'msoffcrypto', 'olefile') if u.find_spec(x) is None]; sys.exit('❌ Error: missing Office build dependencies: ' + ', '.join(m) + '. Run pip install -e . first.') if m else print(u.find_spec('atboffice').submodule_search_locations[0] + '/resources/fonts')")
    # The "*.tests" exclusions below spare names starting with "at": ATBOffice computes T.TEST and
    # others in a module named "tests", and Nuitka lets an exclusion win over any inclusion.
    OFFICE_ARGS=()
    for font in "$OFFICE_FONT_DIR"/*.ttf "$OFFICE_FONT_DIR/OFL.txt"; do
        [ -f "$font" ] || { echo "❌ Error: $font is missing." >&2; exit 1; }
        OFFICE_ARGS+=( "--include-data-files=$font=atboffice/resources/fonts/$(basename "$font")" )
    done

    PYTHONPATH=src "$VENV_PYTHON" -m nuitka \
        --standalone \
        --lto="${NUITKA_LTO:-no}" \
        --macos-create-app-bundle \
        --macos-app-icon="$ICON_PATH" \
        --macos-app-name="$APP_NAME" \
        --macos-app-version="$APP_VERSION" \
        --macos-target-arch="$TARGET_ARCH" \
        --macos-disable-console \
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
        --include-module=rarfile \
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
        "${EPUB_ARGS[@]}" \
        "${EXTRA_BUILD_ARGS[@]}" \
        "${OFFICE_ARGS[@]}" \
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
        --output-dir="$ARCH_OUTPUT_DIR" \
        --assume-yes-for-downloads \
        "$ENTRY_POINT"

    if [ -d "$ARCH_OUTPUT_DIR/run_atbcmder.app" ]; then
        rm -rf "$APP_BUNDLE"
        mv "$ARCH_OUTPUT_DIR/run_atbcmder.app" "$APP_BUNDLE"
    fi

    # Clean redundant non-runtime assets from bundle
    bash "$PROJECT_ROOT/scripts/prune_bundle.sh" "$APP_BUNDLE"

    # Inject native ATBLicenseKit dylib into Contents/Frameworks
    echo "🔨 Injecting ATBLicenseKit.dylib into $APP_BUNDLE/Contents/Frameworks..."
    local SWIFT_DYLIB="$PROJECT_ROOT/swift/build/libATBLicenseKit.dylib"
    # Check: rebuild if dylib missing OR if it doesn't contain the required TARGET_ARCH.
    # A stale single-arch dylib from a previous build would otherwise be silently
    # injected into the bundle for the wrong architecture.
    local _needs_build=0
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
        local _dylib_info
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

    local ATBSYS_BIN="$APP_BUNDLE/Contents/Resources/bin/atbsys"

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
    # 3. Metadata & Entitlements Injection
    # ==========================================
    echo "🔧 [2/5] Injecting metadata and Hardened Runtime entitlements..."

    # Inject qt.conf for PySide6 initialization fix
    mkdir -p "$APP_BUNDLE/Contents/Resources"
    cat <<EOF > "$APP_BUNDLE/Contents/Resources/qt.conf"
[Paths]
Prefix = ../MacOS
Plugins = PySide6/qt-plugins
Imports = PySide6
Qml2Imports = PySide6/qml
EOF

    # Configure Info.plist
    INFO_PLIST="$APP_BUNDLE/Contents/Info.plist"
    cp -f "$PROJECT_ROOT/$ICON_PATH" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
    if ! cmp -s "$PROJECT_ROOT/$ICON_PATH" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"; then
        echo "❌ Error: bundled Contents/Resources/AppIcon.icns does not match $ICON_PATH." >&2
        exit 1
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

    # Privacy descriptions
    plutil -replace NSCameraUsageDescription -string "ATBCmder requires camera access to initialize the QtMultimedia framework used for local video file rendering and preview." "$INFO_PLIST"
    plutil -replace NSMicrophoneUsageDescription -string "ATBCmder requires microphone access to initialize the QtMultimedia framework used for decoding and playing local audio tracks." "$INFO_PLIST"

    # Generate Hardened Runtime entitlements (No Sandbox for Direct Distribution)
    ENTITLEMENTS_FILE="${ARCH_OUTPUT_DIR}/entitlements.dmg.plist"
    cat <<EOF > "$ENTITLEMENTS_FILE"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <!-- Hardened Runtime Exemptions for PySide6 / Python -->
    <key>com.apple.security.cs.allow-unsigned-executable-memory</key>
    <true/>
    <key>com.apple.security.cs.disable-library-validation</key>
    <true/>
    <key>com.apple.security.cs.allow-jit</key>
    <true/>
</dict>
</plist>
EOF

    # ==========================================
    # 3.5. Post-build: 二进制补丁扫描 itms-services
    # ==========================================
    echo "🔍 [2.5/5] Post-build binary scan: patching itms-services in .app bundle..."
    python3 "$PROJECT_ROOT/scripts/patch_itms_services.py" "$APP_BUNDLE"

    CAN_RUN_SMOKE=0
    if [ "$TARGET_ARCH" = "$(uname -m)" ]; then
        CAN_RUN_SMOKE=1
    elif [ "$(uname -m)" = "arm64" ] && [ "$TARGET_ARCH" = "x86_64" ] && arch -x86_64 /usr/bin/true 2>/dev/null; then
        CAN_RUN_SMOKE=1
    fi

    if [ "$CAN_RUN_SMOKE" = "1" ]; then
        echo "🧪 [2.8/5] Running bundle integrity smoke test..."
        "$APP_BUNDLE/Contents/MacOS/run_atbcmder" --smoke-test || {
            echo "❌ Error: App bundle smoke test failed! Critical modules are missing." >&2
            exit 1
        }
    else
        echo "⚠️ [2.8/5] Skipping smoke test: cross-compiling $TARGET_ARCH on $(uname -m) without execution capability."
    fi

    # ==========================================
    # 4. Deep Code Signing
    # ==========================================
    echo "🔐 [3/5] Deep signing application with Developer ID..."

    echo "   -> Removing quarantine attributes..."
    /usr/bin/xattr -cr "$APP_BUNDLE"

    echo "   -> Fixing permissions for non-code files..."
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
        local max_retries=10
        local attempt=1
        
        while [ $attempt -le $max_retries ]; do
            if [ "$SIGN_IDENTITY" != "-" ] && [ "$use_timestamp" = "yes" ]; then
                if codesign --force --timestamp --sign "$SIGN_IDENTITY" "$@" "$filepath" 2>/dev/null; then
                    return 0
                fi
            else
                if codesign --force --timestamp=none --sign "$SIGN_IDENTITY" "$@" "$filepath" 2>/dev/null; then
                    return 0
                fi
            fi
            
            echo "   ⚠️  Codesign failed for $(basename "$filepath"). Retrying in 10s (Attempt $attempt of $max_retries)..."
            sleep 10
            ((attempt++))
        done
        
        echo "❌ Failed to sign $filepath after $max_retries attempts."
        exit 1
    }

    echo "   -> Signing internal libraries and helper executables..."
    find "$APP_BUNDLE/Contents/MacOS" -type f | while read -r filepath; do
        if [[ "$filepath" != *"/$APP_NAME" ]] && [[ "$filepath" != *"/run_atbcmder" ]]; then
            if file "$filepath" | grep -q "Mach-O.*executable"; then
                echo "      -> Signing helper executable with Hardened Runtime & entitlements: $(basename "$filepath")"
                sign_file_with_retry "$filepath" "yes" --options runtime --entitlements "$ENTITLEMENTS_FILE"
                sleep 0.3
            elif file "$filepath" | grep -q "Mach-O"; then
                # Apple Notary requires timestamps for all Mach-O executables
                sign_file_with_retry "$filepath" "yes"
                sleep 0.3 # Small delay to prevent hammering the timestamp server
            else
                # Non-Mach-O data files must be signed to satisfy bundle sealing, 
                # but don't need a secure timestamp.
                sign_file_with_retry "$filepath" "no"
            fi
        fi
    done

    if [ -d "$APP_BUNDLE/Contents/Resources/bin" ]; then
        echo "   -> Signing resource binaries..."
        find "$APP_BUNDLE/Contents/Resources/bin" -type f | while read -r filepath; do
            if file "$filepath" | grep -q "Mach-O.*executable"; then
                sign_file_with_retry "$filepath" "yes" --options runtime --entitlements "$ENTITLEMENTS_FILE"
                sleep 0.3
            elif file "$filepath" | grep -q "Mach-O"; then
                sign_file_with_retry "$filepath" "yes"
                sleep 0.3
            fi
        done
    fi

    if [ -d "$APP_BUNDLE/Contents/Frameworks" ]; then
        echo "   -> Signing frameworks..."
        find "$APP_BUNDLE/Contents/Frameworks" -name "*.framework" -type d | while read -r framework; do
            sign_file_with_retry "$framework" "yes"
            sleep 0.3
        done
        find "$APP_BUNDLE/Contents/Frameworks" -name "*.dylib" -type f | while read -r dylib; do
            sign_file_with_retry "$dylib" "yes"
            sleep 0.3
        done
    fi

    echo "   -> Signing main application bundle..."
    sign_file_with_retry "$APP_BUNDLE" "yes" --options runtime --entitlements "$ENTITLEMENTS_FILE"

    # ==========================================
    # 5. DMG Packaging & Signing
    # ==========================================
    echo "📦 [4/5] Packaging signed App into DMG..."

    TMP_DIR=$(mktemp -d)
    trap 'rm -rf "$TMP_DIR"' EXIT INT TERM
    cp -a "$APP_BUNDLE" "$TMP_DIR/"
    ln -s /Applications "$TMP_DIR/Applications"

    rm -f "$DMG_PATH"
    hdiutil create -volname "$APP_NAME" -srcfolder "$TMP_DIR" -ov -format ULMO "$DMG_PATH"
    rm -rf "$TMP_DIR"
    trap - EXIT INT TERM

    echo "   -> Signing DMG image..."
    sign_file_with_retry "$DMG_PATH" "yes"

    # ==========================================
    # 6. Apple Notarization Pipeline
    # ==========================================
    echo "🌐 [5/5] Checking Apple Notarization credentials..."

    local NOTARY_CMD=""
    local EFFECTIVE_NOTARY_PROFILE=""
    if [ "${SIGN_IDENTITY:-}" = "-" ]; then
        echo "⚠️  Ad-hoc signing (-) cannot be notarized. Skipping notarization."
    else
        if [ -n "${NOTARY_PROFILE:-}" ]; then
            EFFECTIVE_NOTARY_PROFILE="$NOTARY_PROFILE"
            NOTARY_CMD="xcrun notarytool submit \"$DMG_PATH\" --keychain-profile \"$NOTARY_PROFILE\" --wait"
        elif [ -n "${APPLE_ID:-}" ] && [ -n "${APPLE_PASSWORD:-}" ]; then
            NOTARY_CMD="xcrun notarytool submit \"$DMG_PATH\" --apple-id \"$APPLE_ID\" --password \"$APPLE_PASSWORD\" --team-id \"$TEAM_ID\" --wait"
        elif [ -n "${DEFAULT_NOTARY_PROFILE:-}" ]; then
            EFFECTIVE_NOTARY_PROFILE="$DEFAULT_NOTARY_PROFILE"
            NOTARY_CMD="xcrun notarytool submit \"$DMG_PATH\" --keychain-profile \"$DEFAULT_NOTARY_PROFILE\" --wait"
        fi

        if [ -n "$NOTARY_CMD" ]; then
            echo "   -> Submitting DMG to Apple Notary Service..."
            set +e
            NOTARY_OUTPUT=$(eval "$NOTARY_CMD" 2>&1)
            NOTARY_EXIT_CODE=$?
            set -e

            echo "$NOTARY_OUTPUT"

            if [ $NOTARY_EXIT_CODE -eq 0 ] && echo "$NOTARY_OUTPUT" | grep -q "status: Accepted"; then
                echo "   -> Stapling notarization ticket to DMG..."
                xcrun stapler staple "$DMG_PATH"
                echo "✅ Notarization complete and ticket stapled!"
            else
                echo "❌ Notarization failed or returned 'Invalid'."
                echo "   (Note: Apple Notary Service requires signing with a 'Developer ID Application' certificate."
                echo "    App Store certificates such as '3rd Party Mac Developer Application' will be rejected by Notary Service.)"
                SUBMISSION_ID=$(echo "$NOTARY_OUTPUT" | grep -E "id: [0-9a-f-]+" | head -n 1 | awk '{print $2}' || true)
                if [ -n "$SUBMISSION_ID" ] && [ -n "$EFFECTIVE_NOTARY_PROFILE" ]; then
                    echo "   To view Apple's detailed rejection log, run:"
                    echo "   xcrun notarytool log $SUBMISSION_ID --keychain-profile $EFFECTIVE_NOTARY_PROFILE"
                fi
                return 1
            fi
        else
            echo "⚠️  No Apple Notarization credentials detected (NOTARY_PROFILE or APPLE_ID/APPLE_PASSWORD)."
            echo "   DMG has been signed, but notarization step was skipped."
        fi
    fi

    # SHA-256 sidecar consumed by the in-app updater (upload it next to the DMG).
    (cd "$(dirname "$DMG_PATH")" && shasum -a 256 "$(basename "$DMG_PATH")" > "$(basename "$DMG_PATH").sha256")
    echo "   -> Wrote checksum: ${DMG_PATH}.sha256"

    echo "🎉 Successfully built DMG for ${TARGET_ARCH}: ${DMG_PATH}"
}

if [ "$TARGET_ARCH_MODE" = "all" ]; then
    build_single_arch "arm64"
    build_single_arch "x86_64"
else
    build_single_arch "$TARGET_ARCH_MODE"
fi

echo "✨ All tasks finished successfully!"
