#!/bin/bash
# Build ATBCmder into a macOS .app bundle using Nuitka

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"

APP_NAME="ATBCmder"
APP_VERSION="3.0.0"
ENTRY_POINT="run_atbcmder.py"
ICON_PATH="resource/AppIcon.icns"
OUTPUT_DIR="$PROJECT_ROOT/build"

echo "Building $APP_NAME using Nuitka..."

# The committed AppIcon.icns is the single source of truth (#184): never
# regenerate it from the PNG artwork, which is a different design.
if [ ! -f "$ICON_PATH" ]; then
    echo "❌ Error: $ICON_PATH not found. Restore it from git; do not regenerate it." >&2
    exit 1
fi

mkdir -p "$OUTPUT_DIR"

# Build with Nuitka using conda env
    # Prepare optional Nuitka arguments for EPUB support (default: lightweight without WebEngine)
    BUILD_WEBENGINE="${BUILD_WEBENGINE:-0}"
    EPUB_ARGS=()
    # Always include ebooklib because it's tiny and required for the fallback SimpleEpubPanel
    EPUB_ARGS+=( "--include-package=ebooklib" )

    if [ "$BUILD_WEBENGINE" = "0" ]; then
        echo "   -> Excluding PySide6.QtWebEngine* to build a lightweight bundle (saves ~120MB package & ~100MB RAM)..."
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineWidgets" )
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineCore" )
    fi

    # Parallel compiler jobs control
    EXTRA_BUILD_ARGS=()
    if [ -n "${NUITKA_JOBS:-}" ]; then
        EXTRA_BUILD_ARGS+=( "--jobs=$NUITKA_JOBS" )
    fi
export LDFLAGS="${LDFLAGS:-} -Wl,-needed_framework,AppKit"
PACKAGE_METADATA=$(conda run -n ATBCmder --no-capture-output python "$PROJECT_ROOT/scripts/package_metadata.py" --check-runtime --shell)
read -r APP_VERSION BUILD_NUMBER <<< "$PACKAGE_METADATA"
"${PYTHON_BIN:-python3}" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --check --arch "${TARGET_ARCH:-$(uname -m)}"

conda run -n ATBCmder --no-capture-output python "$PROJECT_ROOT/scripts/check_cloud_dependencies.py" --install

PYTHONPATH=src conda run -n ATBCmder python -m nuitka \
    --standalone \
    --macos-create-app-bundle \
    --macos-app-icon="$ICON_PATH" \
    --macos-app-name="$APP_NAME" \
    --macos-app-version="$APP_VERSION" \
    --macos-disable-console \
    --enable-plugin=pyside6 \
    --include-qt-plugins=sensible,multimedia \
    --noinclude-qt-translations \
    --include-package=atbcmder \
    --include-package-data=atbcmder \
    --include-package-data=pypinyin \
    --include-package-data=qdarktheme \
    --include-package-data=docx \
    --include-package-data=pptx \
    --include-package=fsspec \
    --include-package=smbprotocol \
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
    --include-package=pygments \
    --include-package=mutagen \
    --include-package=yaml \
    --include-package=docx \
    --include-package=pptx \
    --include-package=openpyxl \
    --include-package=xlrd \
    --include-package=defusedxml \
    --include-package=AppKit \
    --include-data-dir=src/atbcmder/resources=atbcmder/resources \
    --include-data-dir=src/atbcmder/locale=atbcmder/locale \
    --include-data-dir=resource=resource \
    "${EPUB_ARGS[@]}" \
    "${EXTRA_BUILD_ARGS[@]}" \
    --nofollow-import-to="*.tests" \
    --nofollow-import-to="*.testing" \
    --nofollow-import-to=numpy.tests \
    --nofollow-import-to=numpy.typing.tests \
    --nofollow-import-to=fsspec.tests \
    --nofollow-import-to=fitz \
    --nofollow-import-to=pymupdf \
    --nofollow-import-to=pytest \
    --nofollow-import-to=cv2 \
    --nofollow-import-to=invoke \
    --nofollow-import-to=jinja2 \
    --output-dir="$OUTPUT_DIR" \
    --assume-yes-for-downloads \
    "$ENTRY_POINT"

if [ -d "$OUTPUT_DIR/run_atbcmder.app" ]; then
    rm -rf "$OUTPUT_DIR/${APP_NAME}.app"
    mv "$OUTPUT_DIR/run_atbcmder.app" "$OUTPUT_DIR/${APP_NAME}.app"
fi

APP_BUNDLE="$OUTPUT_DIR/${APP_NAME}.app"
mkdir -p "$APP_BUNDLE/Contents/Resources"
cp -f "$PROJECT_ROOT/$ICON_PATH" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
if ! cmp -s "$PROJECT_ROOT/$ICON_PATH" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"; then
    echo "❌ Error: bundled Contents/Resources/AppIcon.icns does not match $ICON_PATH." >&2
    exit 1
fi
/usr/bin/plutil -replace CFBundleIconFile -string "AppIcon.icns" "$APP_BUNDLE/Contents/Info.plist"
/usr/bin/plutil -replace CFBundleVersion -string "$BUILD_NUMBER" "$APP_BUNDLE/Contents/Info.plist"
/usr/bin/plutil -replace LSMinimumSystemVersion -string "$MACOSX_DEPLOYMENT_TARGET" "$APP_BUNDLE/Contents/Info.plist"

# Clean redundant non-runtime assets from bundle
echo "🧹 Pruning unnecessary files and unused assets from app bundle..."
find "$APP_BUNDLE" -name "*.po" -delete 2>/dev/null || true
find "$APP_BUNDLE" -name "IconComposer*" -delete 2>/dev/null || true
find "$APP_BUNDLE" -name "Headers" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name "PrivateHeaders" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name ".keep_dir.txt" -delete 2>/dev/null || true
rm -f "$APP_BUNDLE/Contents/MacOS"/libtesseract* "$APP_BUNDLE/Contents/MacOS"/libx265* "$APP_BUNDLE/Contents/MacOS"/libaom* "$APP_BUNDLE/Contents/MacOS"/libSvtAv1Enc* "$APP_BUNDLE/Contents/MacOS"/librav1e* "$APP_BUNDLE/Contents/MacOS"/libleptonica* 2>/dev/null || true

# Build and inject atbsys bridge
echo "🔨 Building and injecting atbsys bridge..."
TARGET_ARCH="$(uname -m)"
mkdir -p "$APP_BUNDLE/Contents/Resources/bin" "$APP_BUNDLE/Contents/MacOS"
ATBSYS_BIN="$APP_BUNDLE/Contents/Resources/bin/atbsys"
"${PYTHON_BIN:-python3}" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py" --arch "$TARGET_ARCH" --output "$ATBSYS_BIN"
chmod 755 "$ATBSYS_BIN"
cp -a "$ATBSYS_BIN" "$APP_BUNDLE/Contents/MacOS/atbsys"
chmod 755 "$APP_BUNDLE/Contents/MacOS/atbsys"
ln -sf atbsys "$APP_BUNDLE/Contents/Resources/bin/mole-bridge"
ln -sf atbsys "$APP_BUNDLE/Contents/MacOS/mole-bridge"
echo "Build completed. App bundle is at $APP_BUNDLE"
