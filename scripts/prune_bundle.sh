#!/bin/bash
# Remove files the app never reads at runtime from a built ATBCmder.app.
# Every build script calls this once after Nuitka, before signing.

set -eo pipefail

APP_BUNDLE="${1:?Usage: $0 <path/to/ATBCmder.app>}"
if [ ! -d "$APP_BUNDLE/Contents" ]; then
    echo "❌ Error: $APP_BUNDLE is not an app bundle." >&2
    exit 1
fi

echo "🧹 Pruning files unused at runtime from $APP_BUNDLE..."
BEFORE_KB=$(du -sk "$APP_BUNDLE" | cut -f1)

# Translation sources and template: only the compiled .mo catalogs are loaded.
find "$APP_BUNDLE" \( -name "*.po" -o -name "*.pot" \) -type f -delete
find "$APP_BUNDLE" -name "IconComposer*" -delete
find "$APP_BUNDLE" -name ".keep_dir.txt" -delete
find "$APP_BUNDLE" \( -name "Headers" -o -name "PrivateHeaders" \) -type d -prune -exec rm -rf {} +

# Video encoders and OCR libraries some wheels ship; nothing in the app loads them.
rm -f "$APP_BUNDLE/Contents/MacOS"/libtesseract* "$APP_BUNDLE/Contents/MacOS"/libx265* \
      "$APP_BUNDLE/Contents/MacOS"/libaom* "$APP_BUNDLE/Contents/MacOS"/libSvtAv1Enc* \
      "$APP_BUNDLE/Contents/MacOS"/librav1e* "$APP_BUNDLE/Contents/MacOS"/libleptonica*

# googleapiclient ships ~600 discovery documents (~108 MB). The Drive VFS builds
# only drive v3 (vfs/gdrive_vfs.py, vfs/cloud_auth.py), so keep that one.
DISCOVERY_DIR="$APP_BUNDLE/Contents/MacOS/googleapiclient/discovery_cache/documents"
if [ -d "$DISCOVERY_DIR" ]; then
    if [ ! -f "$DISCOVERY_DIR/drive.v3.json" ]; then
        echo "❌ Error: drive.v3.json missing from $DISCOVERY_DIR; Google Drive would break." >&2
        exit 1
    fi
    find "$DISCOVERY_DIR" -type f ! -name "drive.v3.json" -delete
fi

# ATBOffice ships CJK fonts, dictionaries and catalogs (70 MB) that the embedded engine
# does without. A build that lacks the Latin fonts would lay documents out differently.
OFFICE_RESOURCES="$APP_BUNDLE/Contents/MacOS/atboffice/resources"
rm -rf "$OFFICE_RESOURCES/fonts/cjk" "$OFFICE_RESOURCES/dict" "$OFFICE_RESOURCES/locale"
if [ ! -f "$OFFICE_RESOURCES/fonts/Carlito-Regular.ttf" ]; then
    echo "❌ Error: Carlito-Regular.ttf missing from $OFFICE_RESOURCES/fonts." >&2
    exit 1
fi
for unwanted in fonts/cjk dict locale; do
    if [ -e "$OFFICE_RESOURCES/$unwanted" ]; then
        echo "❌ Error: $OFFICE_RESOURCES/$unwanted must not be bundled." >&2
        exit 1
    fi
done

AFTER_KB=$(du -sk "$APP_BUNDLE" | cut -f1)
echo "   -> Pruned $(( (BEFORE_KB - AFTER_KB) / 1024 )) MB ($(( BEFORE_KB / 1024 )) MB -> $(( AFTER_KB / 1024 )) MB)."
