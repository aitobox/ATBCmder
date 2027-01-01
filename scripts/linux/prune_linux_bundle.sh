#!/bin/bash
# Remove files the app never reads at runtime from a Linux Nuitka bundle.
#
# Usage: scripts/linux/prune_linux_bundle.sh [build/linux/atbcmder.dist]
# Env:   BUILD_WEBENGINE=1 keeps the QML/Quick libraries that QtWebEngine needs.
#
# A Qt library is removed only when no other library left in the bundle needs it,
# so pruning can never break a plugin that links it.

set -euo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
DIST_DIR="${1:-${LINUX_BUILD_DIR:-$PROJECT_ROOT/build/linux}/atbcmder.dist}"
if [ ! -x "$DIST_DIR/ATBCmder" ]; then
    echo "❌ Error: $DIST_DIR is not an ATBCmder Linux bundle." >&2
    exit 1
fi
DIST_DIR=$(cd "$DIST_DIR" && pwd)

echo "🧹 Pruning files unused at runtime from $DIST_DIR..."
BEFORE_KB=$(du -sk "$DIST_DIR" | cut -f1)

# Translation sources: drop a .po only when its compiled .mo sits beside it.
while IFS= read -r -d '' po; do
    if [ -f "${po%.po}.mo" ]; then
        rm -f "$po"
    else
        echo "   -> Keeping $po: no compiled .mo next to it."
    fi
done < <(find "$DIST_DIR" -name "*.po" -type f -print0)
find "$DIST_DIR" -name "*.pot" -type f -delete
find "$DIST_DIR" -name ".keep_dir.txt" -delete

# Video encoders and OCR libraries some wheels ship; nothing in the app loads them.
rm -f "$DIST_DIR"/libtesseract* "$DIST_DIR"/libx265* "$DIST_DIR"/libaom* \
      "$DIST_DIR"/libSvtAv1Enc* "$DIST_DIR"/librav1e* "$DIST_DIR"/libleptonica*

# Qt modules the app does not use.
# ATBCmder runs on Wayland/X11 desktops, never embedded KMS/framebuffer eglfs.
rm -rf "$DIST_DIR/PySide6/qt-plugins/egldeviceintegrations"

# Drop Qt's FFmpeg multimedia plugin when its FFmpeg libraries are not bundled
# (arm64 PySide6 6.8.0.2 links Ubuntu 20.04 FFmpeg 4 without shipping it, while
# libgstreamermediaplugin.so beside it provides the stable host GStreamer 1.0 backend).
FFMPEG_PLUGIN="$DIST_DIR/PySide6/qt-plugins/multimedia/libffmpegmediaplugin.so"
if [ -f "$FFMPEG_PLUGIN" ] && command -v readelf >/dev/null 2>&1; then
    MISSING_FFMPEG=()
    while IFS= read -r dep; do
        case "$dep" in
            libav*.so*|libsw*.so*)
                if [ -z "$(find "$DIST_DIR" -name "$dep" -print -quit)" ]; then
                    MISSING_FFMPEG+=( "$dep" )
                fi
                ;;
        esac
    done < <(readelf -W -d "$FFMPEG_PLUGIN" 2>/dev/null | sed -n 's/.*(NEEDED).*\[\(.*\)\].*/\1/p')
    if [ "${#MISSING_FFMPEG[@]}" -gt 0 ]; then
        echo "   -> Pruning PySide6/qt-plugins/multimedia/libffmpegmediaplugin.so: unbundled FFmpeg (${MISSING_FFMPEG[*]})"
        rm -f "$FFMPEG_PLUGIN"
    fi
fi

PATTERNS=( "libQt63D*" "libQt6Designer*" "libQt6ShaderTools*" )
if [ "${BUILD_WEBENGINE:-0}" = "0" ]; then
    PATTERNS+=( "libQt6Qml*" "libQt6Quick*" )
fi

read_needed() {
    readelf -W -d "$1" 2>/dev/null | sed -n 's/.*(NEEDED).*\[\(.*\)\].*/\1/p'
}

if ! command -v readelf >/dev/null 2>&1; then
    echo "   -> readelf not found: keeping all Qt libraries."
else
    declare -a CANDIDATES=()
    declare -A IS_CANDIDATE=()
    declare -A CANDIDATE_BY_NAME=()
    for pattern in "${PATTERNS[@]}"; do
        while IFS= read -r -d '' lib; do
            if [ -z "${IS_CANDIDATE[$lib]:-}" ]; then
                CANDIDATES+=( "$lib" )
                IS_CANDIDATE["$lib"]=1
                CANDIDATE_BY_NAME["$(basename "$lib")"]="$lib"
            fi
        done < <(find "$DIST_DIR" -maxdepth 3 -name "$pattern" \( -type f -o -type l \) -print0)
    done

    if [ "${#CANDIDATES[@]}" -gt 0 ]; then
        declare -A KEPT_REASON=()
        declare -a QUEUE=()

        mark_kept() {
            local cand="$1" reason="$2" target
            if [ -z "${KEPT_REASON[$cand]:-}" ]; then
                KEPT_REASON["$cand"]="$reason"
                QUEUE+=( "$cand" )
                if [ -L "$cand" ]; then
                    target=$(readlink -f "$cand" 2>/dev/null || true)
                    if [ -n "$target" ] && [ -n "${IS_CANDIDATE[$target]:-}" ] && [ -z "${KEPT_REASON[$target]:-}" ]; then
                        KEPT_REASON["$target"]="$(basename "$cand")"
                        QUEUE+=( "$target" )
                    fi
                fi
            fi
        }

        # Seed reachability from all non-candidate binaries and libraries in the bundle.
        while IFS= read -r -d '' other; do
            [ -n "${IS_CANDIDATE[$other]:-}" ] && continue
            while IFS= read -r dep; do
                [ -n "$dep" ] || continue
                if [ -n "${CANDIDATE_BY_NAME[$dep]:-}" ]; then
                    mark_kept "${CANDIDATE_BY_NAME[$dep]}" "${other#"$DIST_DIR"/}"
                fi
            done < <(read_needed "$other")
        done < <(find "$DIST_DIR" -type f \( -name "*.so" -o -name "*.so.*" -o -perm -u+x \) -print0)

        # Follow transitive DT_NEEDED edges from kept candidates so e.g. a kept
        # libQt6Quick.so.6 also keeps libQt6QmlMeta.so.6 and libQt6QmlModels.so.6.
        q_idx=0
        while [ "$q_idx" -lt "${#QUEUE[@]}" ]; do
            cur="${QUEUE[$q_idx]}"
            q_idx=$((q_idx + 1))
            while IFS= read -r dep; do
                [ -n "$dep" ] || continue
                if [ -n "${CANDIDATE_BY_NAME[$dep]:-}" ]; then
                    mark_kept "${CANDIDATE_BY_NAME[$dep]}" "${cur#"$DIST_DIR"/}"
                fi
            done < <(read_needed "$cur")
        done

        for lib in "${CANDIDATES[@]}"; do
            if [ -n "${KEPT_REASON[$lib]:-}" ]; then
                echo "   -> Keeping $(basename "$lib"): needed by ${KEPT_REASON[$lib]}"
            else
                rm -f "$lib"
            fi
        done
    fi
fi

# googleapiclient ships ~600 discovery documents; the Drive VFS builds only drive v3.
DISCOVERY_DIR="$DIST_DIR/googleapiclient/discovery_cache/documents"
if [ -d "$DISCOVERY_DIR" ]; then
    if [ ! -f "$DISCOVERY_DIR/drive.v3.json" ]; then
        echo "❌ Error: drive.v3.json missing from $DISCOVERY_DIR; Google Drive would break." >&2
        exit 1
    fi
    find "$DISCOVERY_DIR" -type f ! -name "drive.v3.json" -delete
fi

# ATBOffice ships CJK fonts, dictionaries and catalogs (70 MB) that the embedded engine
# does without. A build that lacks the Latin fonts would lay documents out differently.
OFFICE_RESOURCES="$DIST_DIR/atboffice/resources"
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

AFTER_KB=$(du -sk "$DIST_DIR" | cut -f1)
echo "   -> Pruned $(( (BEFORE_KB - AFTER_KB) / 1024 )) MB ($(( BEFORE_KB / 1024 )) MB -> $(( AFTER_KB / 1024 )) MB)."
