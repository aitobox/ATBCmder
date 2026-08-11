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
    if [ "${BUILD_EPUB:-1}" = "1" ]; then
        EPUB_ARGS+=( "--include-package=ebooklib" )
        # PySide6 plugin usually handles webengine automatically if not excluded, but let's ensure it's included:
        # Nuitka automatically handles QtWebEngine if not excluded
    else
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineWidgets" )
        EPUB_ARGS+=( "--nofollow-import-to=PySide6.QtWebEngineCore" )
        EPUB_ARGS+=( "--nofollow-import-to=ebooklib" )
    fi
PYTHONPATH=src conda run -n ATBCmder python -m nuitka \
    --standalone \
    --macos-create-app-bundle \
    --macos-app-icon="$ICON_PATH" \
    --macos-app-name="$APP_NAME" \
    --macos-app-version="1.3.8" \
    --enable-plugin=pyside6 \
    --include-qt-plugins=sensible,multimedia \
    --noinclude-qt-translations \
    --include-package-data=atbcmder \
    --include-package-data=pypinyin \
    --include-package=fsspec \
    --include-package=smbprotocol \
    --include-package=paramiko \
    --include-package=webdav4 \
    --include-package=keyring \
    --include-package=pynput \
    --include-package=send2trash \
    --include-data-dir=resource=resource \
        "${EPUB_ARGS[@]}" \
    --nofollow-import-to=fitz \
    --nofollow-import-to=pymupdf \
        --nofollow-import-to=pytest \
        --nofollow-import-to=keyring.testing \
    --output-dir="$OUTPUT_DIR" \
    --assume-yes-for-downloads \
    "$ENTRY_POINT"

if [ -d "$OUTPUT_DIR/run_atbcmder.app" ]; then
    rm -rf "$OUTPUT_DIR/${APP_NAME}.app"
    mv "$OUTPUT_DIR/run_atbcmder.app" "$OUTPUT_DIR/${APP_NAME}.app"
fi

echo "Build completed. App bundle is at $OUTPUT_DIR/${APP_NAME}.app"
