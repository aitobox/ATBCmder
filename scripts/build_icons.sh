#!/bin/bash
# Regenerate resource/AppIcon.icns and the derived branding PNGs from the SVG
# sources in resource/images/ (AppIcon.svg, AppIcon-small.svg, tray_icon*.svg).
#
# Manual-only: run this after editing the artwork and commit the results. The
# committed AppIcon.icns is the single source of truth for packaging (#184), so
# no build or CI script may call this.

set -e

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
ICON_SET="${PROJECT_ROOT}/resource/AppIcon.iconset"
DEST_ICNS="${PROJECT_ROOT}/resource/AppIcon.icns"

for src in AppIcon.svg AppIcon-small.svg; do
    if [ ! -f "${PROJECT_ROOT}/resource/images/${src}" ]; then
        echo "Error: Source artwork resource/images/${src} not found."
        exit 1
    fi
done

rm -rf "$ICON_SET"
trap 'rm -rf "$ICON_SET"' EXIT

echo "Rendering iconset and branding assets from SVG..."
if [ -n "$PYTHON_BIN" ]; then
    "$PYTHON_BIN" "${PROJECT_ROOT}/scripts/render_icons.py" "$ICON_SET"
else
    conda run -n ATBCmder python "${PROJECT_ROOT}/scripts/render_icons.py" "$ICON_SET"
fi

echo "Converting iconset to icns..."
iconutil -c icns "$ICON_SET" -o "$DEST_ICNS"

echo "Successfully generated $DEST_ICNS"
