#!/bin/bash
# Build ATBCmder into a macOS .app bundle using Nuitka

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"

APP_NAME="ATBCmder"
ENTRY_POINT="run_atbcmder.py"
ICON_PATH="resource/AppIcon.icns"
OUTPUT_DIR="build"

echo "Building $APP_NAME using Nuitka..."

# Ensure icon exists and is up to date
LOGO_PATH="resource/images/IconComposer-iOS-Default-1024x1024@1x.png"
if [ ! -f "$ICON_PATH" ] || [ "$LOGO_PATH" -nt "$ICON_PATH" ]; then
    echo "Icon not found or outdated! Generating icon first..."
    ./scripts/build_icons.sh
fi

mkdir -p "$OUTPUT_DIR"

# Build with Nuitka using conda env
    # Prepare optional Nuitka arguments for EPUB support
    EPUB_ARGS=()
    # Always include ebooklib because it's tiny and required for the fallback SimpleEpubPanel
    EPUB_ARGS+=( "--include-package=ebooklib" )

    if [ "${BUILD_WEBENGINE:-1}" = "0" ]; then
        echo "   -> Excluding PySide6.QtWebEngine* to build a lightweight DMG..."
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineWidgets" )
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineCore" )
    fi
export LDFLAGS="${LDFLAGS:-} -Wl,-needed_framework,AppKit"
PYTHONPATH=src conda run -n ATBCmder python -m nuitka \
    --standalone \
    --macos-create-app-bundle \
    --macos-app-icon="$ICON_PATH" \
    --macos-app-name="$APP_NAME" \
    --macos-app-version="1.9.0" \
    --enable-plugin=pyside6 \
    --include-qt-plugins=sensible,multimedia \
    --noinclude-qt-translations \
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
    --include-package=cv2 \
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
    --include-data-dir=resource=resource \
        "${EPUB_ARGS[@]}" \
    --nofollow-import-to=fitz \
    --nofollow-import-to=pymupdf \
        --nofollow-import-to=pytest \
    --output-dir="$OUTPUT_DIR" \
    --assume-yes-for-downloads \
    "$ENTRY_POINT"

if [ -d "$OUTPUT_DIR/run_atbcmder.app" ]; then
    rm -rf "$OUTPUT_DIR/${APP_NAME}.app"
    mv "$OUTPUT_DIR/run_atbcmder.app" "$OUTPUT_DIR/${APP_NAME}.app"
fi

echo "Build completed. App bundle is at $OUTPUT_DIR/${APP_NAME}.app"
