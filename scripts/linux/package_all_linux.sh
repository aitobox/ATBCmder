#!/bin/bash
# Package build/linux/atbcmder.dist into every Linux release format, in build/linux/out:
#
#   ATBCmder-<ver>-linux-x86_64.tar.gz   install_source = tarball
#   ATBCmder-<ver>-x86_64.AppImage       install_source = appimage  (appimagetool)
#   atbcmder_<ver>_amd64.deb             install_source = deb       (nfpm)
#   atbcmder-<ver>-1.x86_64.rpm          install_source = rpm       (nfpm)
#   PKGBUILD                             AUR recipe for the tarball (install_source = aur)
#
# Env: APP_VERSION (default: pyproject.toml), PYTHON_BIN (default python3),
#      LINUX_BUILD_DIR (default build/linux), NFPM and APPIMAGETOOL (tool paths).

set -euo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$PROJECT_ROOT"

PY="${PYTHON_BIN:-python3}"
NFPM="${NFPM:-nfpm}"
APPIMAGETOOL="${APPIMAGETOOL:-appimagetool}"
BUILD_DIR="${LINUX_BUILD_DIR:-$PROJECT_ROOT/build/linux}"
DIST_DIR="$BUILD_DIR/atbcmder.dist"
STAGE_DIR="$BUILD_DIR/stage"
OUT_DIR="$BUILD_DIR/out"
PACKAGING="$PROJECT_ROOT/packaging/linux"
ICON_SVG="$PROJECT_ROOT/resource/images/AppIcon.svg"
ICON_PNG="$PROJECT_ROOT/resource/images/IconComposer-iOS-Default-256.png"

if [ -z "${APP_VERSION:-}" ]; then
    APP_VERSION=$("$PY" -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
fi
if ! [[ "$APP_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "❌ Error: APP_VERSION must look like 1.2.3, got '$APP_VERSION'." >&2
    exit 1
fi
export APP_VERSION

for required in "$DIST_DIR/ATBCmder" "$DIST_DIR/atbsys"; do
    if [ ! -x "$required" ]; then
        echo "❌ Error: $required is missing. Build the bundle first." >&2
        exit 1
    fi
done

rm -rf "$STAGE_DIR" "$OUT_DIR"
mkdir -p "$STAGE_DIR" "$OUT_DIR"

# Copy the bundle with the license files and stamp the install source the updater reads.
stage_bundle() {
    local dest="$1" source="$2"
    mkdir -p "$dest"
    cp -a "$DIST_DIR/." "$dest/"
    install -m 0644 "$PROJECT_ROOT/LICENSE" "$dest/LICENSE"
    install -m 0644 "$PROJECT_ROOT/docs/LICENSE-COMMERCIAL.md" "$dest/LICENSE-COMMERCIAL.md"
    printf '%s\n' "$source" > "$dest/install_source"
}

# 1. Tarball: also carries the desktop entry and icons for the AUR recipe.
TAR_TOP="ATBCmder-${APP_VERSION}-linux-x86_64"
TARBALL="$OUT_DIR/${TAR_TOP}.tar.gz"
echo "📦 $TARBALL"
stage_bundle "$STAGE_DIR/$TAR_TOP" tarball
install -m 0644 "$PACKAGING/atbcmder.desktop" "$STAGE_DIR/$TAR_TOP/atbcmder.desktop"
install -m 0644 "$ICON_SVG" "$STAGE_DIR/$TAR_TOP/atbcmder.svg"
install -m 0644 "$ICON_PNG" "$STAGE_DIR/$TAR_TOP/atbcmder.png"
tar -C "$STAGE_DIR" --owner=0 --group=0 --numeric-owner -czf "$TARBALL" "$TAR_TOP"

# 2. AppImage.
APPIMAGE="$OUT_DIR/ATBCmder-${APP_VERSION}-x86_64.AppImage"
APPDIR="$STAGE_DIR/ATBCmder.AppDir"
echo "📦 $APPIMAGE"
stage_bundle "$APPDIR" appimage
install -m 0755 "$PACKAGING/AppRun" "$APPDIR/AppRun"
install -m 0644 "$PACKAGING/atbcmder.desktop" "$APPDIR/atbcmder.desktop"
install -m 0644 "$ICON_PNG" "$APPDIR/atbcmder.png"
ln -sf atbcmder.png "$APPDIR/.DirIcon"
ARCH=x86_64 "$APPIMAGETOOL" --no-appstream "$APPDIR" "$APPIMAGE"
chmod 0755 "$APPIMAGE"

# 3 and 4. Debian and RPM packages share one staged tree; only the marker differs.
NFPM_CONFIG="$BUILD_DIR/nfpm.yaml"
sed "s#\./build/linux/stage/atbcmder#${STAGE_DIR}/atbcmder#" "$PACKAGING/nfpm.yaml" > "$NFPM_CONFIG"
stage_bundle "$STAGE_DIR/atbcmder" deb
DEB="$OUT_DIR/atbcmder_${APP_VERSION}_amd64.deb"
echo "📦 $DEB"
"$NFPM" pkg --config "$NFPM_CONFIG" --packager deb --target "$DEB"
printf '%s\n' rpm > "$STAGE_DIR/atbcmder/install_source"
RPM="$OUT_DIR/atbcmder-${APP_VERSION}-1.x86_64.rpm"
echo "📦 $RPM"
"$NFPM" pkg --config "$NFPM_CONFIG" --packager rpm --target "$RPM"

# 5. AUR recipe pinned to the tarball's checksum.
echo "📦 $OUT_DIR/PKGBUILD"
"$PY" "$PROJECT_ROOT/scripts/linux/render_aur_pkgbuild.py" \
    --version "$APP_VERSION" --tarball "$TARBALL" --output "$OUT_DIR/PKGBUILD"

for artifact in "$TARBALL" "$APPIMAGE" "$DEB" "$RPM" "$OUT_DIR/PKGBUILD"; do
    if [ ! -s "$artifact" ]; then
        echo "❌ Error: $artifact was not produced." >&2
        exit 1
    fi
done
echo "✅ Linux packages are in $OUT_DIR:"
ls -l "$OUT_DIR"
