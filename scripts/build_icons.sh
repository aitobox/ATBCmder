#!/bin/bash
# Generate macOS AppIcon.icns from logo.png

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
IMG_SRC="${PROJECT_ROOT}/resource/images/IconComposer-iOS-Default-1024x1024@1x.png"
ICON_SET="${PROJECT_ROOT}/resource/AppIcon.iconset"
DEST_ICNS="${PROJECT_ROOT}/resource/AppIcon.icns"

if [ ! -f "$IMG_SRC" ]; then
    echo "Error: Source image $IMG_SRC not found."
    exit 1
fi

echo "Creating iconset directory..."
mkdir -p "$ICON_SET"

echo "Generating multi-resolution icons..."
sips -z 16 16     "$IMG_SRC" --out "${ICON_SET}/icon_16x16.png" > /dev/null
sips -z 32 32     "$IMG_SRC" --out "${ICON_SET}/icon_16x16@2x.png" > /dev/null
sips -z 32 32     "$IMG_SRC" --out "${ICON_SET}/icon_32x32.png" > /dev/null
sips -z 64 64     "$IMG_SRC" --out "${ICON_SET}/icon_32x32@2x.png" > /dev/null
sips -z 128 128   "$IMG_SRC" --out "${ICON_SET}/icon_128x128.png" > /dev/null
sips -z 256 256   "$IMG_SRC" --out "${ICON_SET}/icon_128x128@2x.png" > /dev/null
sips -z 256 256   "$IMG_SRC" --out "${ICON_SET}/icon_256x256.png" > /dev/null
sips -z 512 512   "$IMG_SRC" --out "${ICON_SET}/icon_256x256@2x.png" > /dev/null
sips -z 512 512   "$IMG_SRC" --out "${ICON_SET}/icon_512x512.png" > /dev/null
sips -z 1024 1024 "$IMG_SRC" --out "${ICON_SET}/icon_512x512@2x.png" > /dev/null

echo "Converting iconset to icns..."
iconutil -c icns "$ICON_SET" -o "$DEST_ICNS"

# Cleanup
rm -rf "$ICON_SET"

echo "Successfully generated $DEST_ICNS"
