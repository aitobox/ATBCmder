#!/bin/bash
# Build ATBCmder into a macOS .app bundle using Nuitka

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"

APP_NAME="ATBCmder"
ENTRY_POINT="run_atbcmder.py"
ICON_PATH="resource/AppIcon.icns"
OUTPUT_DIR="$PROJECT_ROOT/build"

echo "Building $APP_NAME using Nuitka..."

# Ensure icon exists and is up to date
LOGO_PATH="resource/images/IconComposer-iOS-Default-1024x1024@1x.png"
if [ ! -f "$ICON_PATH" ] || [ "$LOGO_PATH" -nt "$ICON_PATH" ]; then
    echo "Icon not found or outdated! Generating icon first..."
    ./scripts/build_icons.sh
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
PYTHONPATH=src conda run -n ATBCmder python -m nuitka \
    --standalone \
    --macos-create-app-bundle \
    --macos-app-icon="$ICON_PATH" \
    --macos-app-name="$APP_NAME" \
    --macos-app-version="2.3.9" \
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
    --nofollow-import-to=stone \
    --output-dir="$OUTPUT_DIR" \
    --assume-yes-for-downloads \
    "$ENTRY_POINT"

if [ -d "$OUTPUT_DIR/run_atbcmder.app" ]; then
    rm -rf "$OUTPUT_DIR/${APP_NAME}.app"
    mv "$OUTPUT_DIR/run_atbcmder.app" "$OUTPUT_DIR/${APP_NAME}.app"
fi

APP_BUNDLE="$OUTPUT_DIR/${APP_NAME}.app"

# Clean redundant non-runtime assets from bundle
echo "🧹 Pruning unnecessary files and unused assets from app bundle..."
find "$APP_BUNDLE" -name "*.po" -delete 2>/dev/null || true
find "$APP_BUNDLE" -name "IconComposer*" -delete 2>/dev/null || true
rm -f "$APP_BUNDLE/Contents/MacOS/resource/AppIcon.icns" 2>/dev/null || true
find "$APP_BUNDLE" -name "Headers" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name "PrivateHeaders" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name ".keep_dir.txt" -delete 2>/dev/null || true
rm -f "$APP_BUNDLE/Contents/MacOS"/libtesseract* "$APP_BUNDLE/Contents/MacOS"/libx265* "$APP_BUNDLE/Contents/MacOS"/libaom* "$APP_BUNDLE/Contents/MacOS"/libSvtAv1Enc* "$APP_BUNDLE/Contents/MacOS"/librav1e* "$APP_BUNDLE/Contents/MacOS"/libleptonica* 2>/dev/null || true

# Build and inject atbsys bridge
echo "🔨 Building and injecting atbsys bridge..."
TARGET_ARCH="$(uname -m)"
case "$TARGET_ARCH" in
    arm64|aarch64) GO_ARCH="arm64" ;;
    x86_64|amd64) GO_ARCH="amd64" ;;
    *) GO_ARCH="$TARGET_ARCH" ;;
esac
ATBSYS_SRC_DIR="$PROJECT_ROOT/src/atbsys-bridge"
mkdir -p "$APP_BUNDLE/Contents/Resources/bin"
mkdir -p "$APP_BUNDLE/Contents/MacOS"

ATBSYS_BIN="$APP_BUNDLE/Contents/Resources/bin/atbsys"
rm -f "$ATBSYS_BIN" "$APP_BUNDLE/Contents/MacOS/atbsys"

if ! command -v go >/dev/null 2>&1; then
    for candidate in /opt/homebrew/bin/go /usr/local/go/bin/go /usr/local/bin/go; do
        if [ -x "$candidate" ]; then
            export PATH="$(dirname "$candidate"):$PATH"
            break
        fi
    done
fi

if command -v go >/dev/null 2>&1; then
    (cd "$ATBSYS_SRC_DIR" && GOOS=darwin GOARCH="$GO_ARCH" go build -ldflags="-s -w" -o "$ATBSYS_BIN" .) || {
        echo "⚠️  Warning: Failed to compile atbsys bridge." >&2
    }
elif [ -f "${HOME}/.local/share/atbcmder/bin/atbsys" ]; then
    echo "   -> Using prebuilt binary from ~/.local/share/atbcmder/bin/atbsys..."
    cp -a "${HOME}/.local/share/atbcmder/bin/atbsys" "$ATBSYS_BIN"
else
    echo "⚠️  Warning: 'go' is not installed and no prebuilt atbsys binary found."
fi

if [ -f "$ATBSYS_BIN" ]; then
    chmod 755 "$ATBSYS_BIN"
    cp -a "$ATBSYS_BIN" "$APP_BUNDLE/Contents/MacOS/atbsys"
    chmod 755 "$APP_BUNDLE/Contents/MacOS/atbsys"
    ln -sf atbsys "$APP_BUNDLE/Contents/Resources/bin/mole-bridge"
    ln -sf atbsys "$APP_BUNDLE/Contents/MacOS/mole-bridge"
    echo "   -> Injected atbsys (and mole-bridge symlink) into Contents/Resources/bin and Contents/MacOS successfully."
fi

echo "Build completed. App bundle is at $OUTPUT_DIR/${APP_NAME}.app"
