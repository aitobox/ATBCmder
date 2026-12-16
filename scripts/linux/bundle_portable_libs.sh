#!/bin/bash
# Copy the non-core Qt/XCB glue libraries into a Linux Nuitka bundle so the portable tarball
# starts on X11 even where the distribution lacks them (Ubuntu 20.04 has no libxcb-cursor0).
#
# Usage: scripts/linux/bundle_portable_libs.sh [build/linux/atbcmder.dist]
# Env:   PORTABLE_LIB_SEARCH_DIRS  colon-separated directories to search instead of ldconfig and
#                                  the standard library directories.
#        PATCHELF                  patchelf binary (default: patchelf, optional).
#
# Each library is copied as its exact SONAME into the bundle root, next to the Qt libraries.
# Core host libraries (glibc, libstdc++, the GPU stack, libX11, libxcb, libxkbcommon, fonts,
# D-Bus) are never copied: bundling them breaks GPU drivers or crashes on newer distributions.

set -euo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
DIST_DIR="${1:-${LINUX_BUILD_DIR:-$PROJECT_ROOT/build/linux}/atbcmder.dist}"
PATCHELF="${PATCHELF:-patchelf}"

if [ ! -d "$DIST_DIR" ]; then
    echo "❌ Error: $DIST_DIR is not a directory." >&2
    exit 1
fi

# Must be bundled: Qt's xcb platform plugin cannot load without it.
REQUIRED_LIBS=( "libxcb-cursor.so.0" )
# Bundled when the build host has them: small xcb-util glue libraries Qt's xcb plugin links,
# plus core Qt6 runtime dependencies (libzstd.so.1, libatomic.so.1) absent on minimal distros.
GLUE_LIBS=(
    "libxcb-util.so.1"
    "libxcb-image.so.0"
    "libxcb-render-util.so.0"
    "libxcb-keysyms.so.1"
    "libxcb-icccm.so.4"
    "libxcb-shape.so.0"
    "libxcb-xinerama.so.0"
    "libxcb-xinput.so.0"
    "libzstd.so.1"
    "libatomic.so.1"
)

# Return 0 when a library belongs to the host and must never be copied into the bundle.
is_host_lib() {
    case "$1" in
        libc.so*|libm.so*|libdl.so*|libpthread.so*|librt.so*|libutil.so*|libresolv.so*|libanl.so*|libnsl.so*|libcrypt.so*|ld-linux*) return 0 ;;
        libstdc++.so*|libgcc_s.so*) return 0 ;;
        libGL.so*|libGLX*|libGLdispatch*|libOpenGL*|libGLES*|libEGL*|libgbm*|libdrm*) return 0 ;;
        libfontconfig*|libfreetype*|libdbus-1*) return 0 ;;
        libX11.so*|libX11-xcb*|libXext*|libXrender*|libXrandr*|libXau*|libXdmcp*) return 0 ;;
        libxcb.so*|libxkbcommon*) return 0 ;;
        libxcb-xkb.so*|libxcb-render.so*|libxcb-shm*|libxcb-sync*|libxcb-xfixes*|libxcb-randr*) return 0 ;;
        libxcb-glx*|libxcb-dri*|libxcb-present*) return 0 ;;
        libwayland-*|libglib-2.0*|libgobject-2.0*|libgio-2.0*|libgthread-2.0*|libz.so*|libuuid.so*|liblzma.so*) return 0 ;;
        libpulse*|libgssapi_krb5*) return 0 ;;
    esac
    return 1
}

# Return 0 for Qt/PySide6 runtime libraries that belong to the wheel, never the host OS.
is_qt_runtime_lib() {
    case "$1" in
        libQt6*|libshiboken6*|libpyside6*) return 0 ;;
    esac
    return 1
}

is_elf() {
    [ -f "$1" ] && [ "$(head -c 4 "$1" | od -An -c | tr -d ' ')" = "177ELF" ]
}

# Print the path of a library by SONAME, or nothing when the build host lacks it.
find_lib() {
    local soname="$1" dir
    if [ -n "${PORTABLE_LIB_SEARCH_DIRS:-}" ]; then
        local IFS=:
        for dir in $PORTABLE_LIB_SEARCH_DIRS; do
            if [ -e "$dir/$soname" ]; then
                printf '%s\n' "$dir/$soname"
                return 0
            fi
        done
        return 0
    fi
    if command -v ldconfig >/dev/null 2>&1; then
        local found
        found=$(ldconfig -p 2>/dev/null | awk -v n="$soname" '$1 == n { print $NF; exit }')
        if [ -n "$found" ] && [ -e "$found" ]; then
            printf '%s\n' "$found"
            return 0
        fi
    fi
    for dir in /usr/lib64 /lib64 /usr/lib/x86_64-linux-gnu /usr/lib/aarch64-linux-gnu /usr/lib /lib; do
        if [ -e "$dir/$soname" ]; then
            printf '%s\n' "$dir/$soname"
            return 0
        fi
    done
    return 0
}

needed_libs() {
    if command -v readelf >/dev/null 2>&1 && is_elf "$1"; then
        readelf -W -d "$1" 2>/dev/null | sed -n 's/.*(NEEDED).*\[\(.*\)\].*/\1/p'
    fi
}

COPIED=()
MISSING=()

# Copy one library (dereferenced) into the bundle root, then its non-host dependencies.
bundle_lib() {
    local soname="$1" required="$2" source dep dep_mode
    if is_host_lib "$soname" || is_qt_runtime_lib "$soname"; then
        if [ "$required" != "dependency" ] && [ "$required" != "qt-dep" ]; then
            echo "   -> Skipping host library $soname."
        fi
        return 0
    fi
    if [ -e "$DIST_DIR/$soname" ]; then
        return 0
    fi
    source=$(find_lib "$soname")
    if [ -z "$source" ]; then
        if [ "$required" = "required" ] || [ "$required" = "qt-dep" ]; then
            MISSING+=( "$soname" )
        else
            echo "   -> $soname is not on the build host; not bundled."
        fi
        return 0
    fi
    install -m 0644 "$(readlink -f "$source")" "$DIST_DIR/$soname"
    COPIED+=( "$soname" )
    echo "   -> Bundled $soname"
    dep_mode="dependency"
    if [ "$required" = "required" ] || [ "$required" = "qt-dep" ]; then
        dep_mode="qt-dep"
    fi
    while IFS= read -r dep; do
        [ -n "$dep" ] || continue
        bundle_lib "$dep" "$dep_mode"
    done < <(needed_libs "$DIST_DIR/$soname")
}

echo "📚 Bundling portable Qt/XCB glue libraries into $DIST_DIR..."
for soname in "${REQUIRED_LIBS[@]}"; do
    bundle_lib "$soname" required
done
for soname in "${GLUE_LIBS[@]}"; do
    bundle_lib "$soname" optional
done

# Anything else the bundled Qt XCB, Network, or imageformat libraries link that the host may lack
# (e.g. libxcb-*, libSM/libICE, libbrotlidec, libtiff.so.5 and libwebp.so.6 in arm64 PySide6 6.8).
while IFS= read -r -d '' qt_lib; do
    while IFS= read -r dep; do
        [ -n "$dep" ] || continue
        bundle_lib "$dep" qt-dep
    done < <(needed_libs "$qt_lib")
done < <(find "$DIST_DIR" \( \
    -name 'libqxcb.so' -o -name 'libQt6XcbQpa.so*' -o -name 'libQt6Network.so*' \
    -o -name 'libqtiff.so' -o -name 'libqwebp.so' \
\) -type f -print0)

if [ "${#MISSING[@]}" -gt 0 ]; then
    echo "❌ Error: required libraries are missing on the build host: ${MISSING[*]}" >&2
    echo "   Install the missing runtime packages (e.g. xcb-util-cursor / libxcb-cursor0, libbrotli1, libsm6, libice6, libtiff5, libwebp6) and run again." >&2
    exit 1
fi

# The glue libraries sit in the bundle root and find each other through $ORIGIN.
if [ "${#COPIED[@]}" -gt 0 ] && command -v "$PATCHELF" >/dev/null 2>&1; then
    for soname in "${COPIED[@]}"; do
        if is_elf "$DIST_DIR/$soname"; then
            "$PATCHELF" --set-rpath '$ORIGIN' "$DIST_DIR/$soname"
        fi
    done
    # Qt plugins live in subdirectories; make sure they search the bundle root too.
    while IFS= read -r -d '' plugin; do
        is_elf "$plugin" || continue
        rel=$(realpath --relative-to="$(dirname "$plugin")" "$DIST_DIR")
        current=$("$PATCHELF" --print-rpath "$plugin" 2>/dev/null || true)
        case ":$current:" in
            *":\$ORIGIN/$rel:"*) ;;
            *) "$PATCHELF" --set-rpath "${current:+$current:}\$ORIGIN/$rel" "$plugin" ;;
        esac
    done < <(find "$DIST_DIR" -mindepth 2 \( -name 'libqxcb.so' -o -name 'libqtiff.so' -o -name 'libqwebp.so' \) -type f -print0)
    # Ensure root Qt libraries whose dependencies we bundled also search $ORIGIN.
    while IFS= read -r -d '' qt_root_lib; do
        is_elf "$qt_root_lib" || continue
        current=$("$PATCHELF" --print-rpath "$qt_root_lib" 2>/dev/null || true)
        case ":$current:" in
            *":\$ORIGIN:"*) ;;
            *) "$PATCHELF" --set-rpath "${current:+$current:}\$ORIGIN" "$qt_root_lib" ;;
        esac
    done < <(find "$DIST_DIR" -maxdepth 1 \( -name 'libQt6XcbQpa.so*' -o -name 'libQt6Network.so*' \) -type f -print0)
elif [ "${#COPIED[@]}" -gt 0 ]; then
    echo "   -> patchelf not found; leaving RPATHs unchanged."
fi

echo "✅ Bundled ${#COPIED[@]} portable libraries."
