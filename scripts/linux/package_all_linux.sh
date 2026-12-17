#!/bin/bash
# Package build/linux/atbcmder.dist into the Linux release formats, in build/linux/out:
#
#   ATBCmder-<ver>-linux-<arch>.tar.gz   install_source = tarball   (x86_64 and arm64)
#   ATBCmder-<ver>-linux-x86_64.AppImage install_source = appimage  (appimagetool, x86_64 only)
#   atbcmder_<ver>_<deb_arch>.deb        install_source = deb       (nfpm, amd64 and arm64)
#   atbcmder-<ver>-1.<rpm_arch>.rpm      install_source = rpm       (nfpm, x86_64 and aarch64)
#   PKGBUILD & .SRCINFO                  AUR recipe for the tarball (install_source = aur, x86_64 only)
#
# The tarball unpacks to ATBCmder-<ver>-linux-<arch>/ with the bin/atbcmder launcher and a
# README.txt that states the glibc / GLIBCXX floor of that architecture.
#
# Env: APP_VERSION (default: pyproject.toml), PYTHON_BIN (default python3),
#      LINUX_BUILD_DIR (default build/linux), NFPM and APPIMAGETOOL (tool paths),
#      TARGET_ARCH (x86_64 | arm64, default: this machine),
#      PACKAGE_FORMATS (all | tarball, default: all).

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

# Normalize the architecture name the way the updater does (amd64 -> x86_64, aarch64 -> arm64).
RAW_ARCH="${TARGET_ARCH:-$(uname -m)}"
case "$RAW_ARCH" in
    x86_64|amd64) TARGET_ARCH=x86_64 ;;
    aarch64|arm64) TARGET_ARCH=arm64 ;;
    *)
        echo "❌ Error: TARGET_ARCH must be x86_64 or arm64, got '$RAW_ARCH'." >&2
        exit 1
        ;;
esac
case "$TARGET_ARCH" in
    x86_64)
        GLIBC_MIN="2.28"
        GLIBCXX_MIN="3.4.25"
        DISTROS="Ubuntu 20.04+, Debian 10+, Fedora 36+, RHEL/AlmaLinux/Rocky 8+, openSUSE Leap 15+"
        NFPM_ARCH="amd64"
        DEB_ARCH="amd64"
        RPM_ARCH="x86_64"
        ;;
    arm64)
        GLIBC_MIN="2.31"
        GLIBCXX_MIN="3.4.28"
        DISTROS="Ubuntu 20.04+, Debian 11+, Raspberry Pi OS Bullseye+, Fedora 36+, RHEL/AlmaLinux/Rocky 9+"
        NFPM_ARCH="arm64"
        DEB_ARCH="arm64"
        RPM_ARCH="aarch64"
        ;;
esac
export NFPM_ARCH
PACKAGE_FORMATS="${PACKAGE_FORMATS:-all}"
case "$PACKAGE_FORMATS" in
    all|tarball) ;;
    *)
        echo "❌ Error: PACKAGE_FORMATS must be all or tarball, got '$PACKAGE_FORMATS'." >&2
        exit 1
        ;;
esac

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

# 1. Tarball: the launcher, a README with the ABI floor, and the desktop entry and icons
#    for the AUR recipe and optional desktop integration.
TAR_TOP="ATBCmder-${APP_VERSION}-linux-${TARGET_ARCH}"
TARBALL="$OUT_DIR/${TAR_TOP}.tar.gz"
echo "📦 $TARBALL"
stage_bundle "$STAGE_DIR/$TAR_TOP" tarball
install -d -m 0755 "$STAGE_DIR/$TAR_TOP/bin"
install -m 0755 "$PACKAGING/bin-atbcmder" "$STAGE_DIR/$TAR_TOP/bin/atbcmder"
sed -e "s/@VERSION@/${APP_VERSION}/g" \
    -e "s/@ARCH@/${TARGET_ARCH}/g" \
    -e "s/@GLIBC_MIN@/${GLIBC_MIN}/g" \
    -e "s/@GLIBCXX_MIN@/${GLIBCXX_MIN}/g" \
    -e "s#@DISTROS@#${DISTROS}#g" \
    "$PACKAGING/TARBALL_README.txt.in" > "$STAGE_DIR/$TAR_TOP/README.txt"
chmod 0644 "$STAGE_DIR/$TAR_TOP/README.txt"
install -m 0644 "$PACKAGING/atbcmder.desktop" "$STAGE_DIR/$TAR_TOP/atbcmder.desktop"
install -m 0644 "$ICON_SVG" "$STAGE_DIR/$TAR_TOP/atbcmder.svg"
install -m 0644 "$ICON_PNG" "$STAGE_DIR/$TAR_TOP/atbcmder.png"
tar -C "$STAGE_DIR" --owner=0 --group=0 --numeric-owner -czf "$TARBALL" "$TAR_TOP"

if [ "$PACKAGE_FORMATS" = "tarball" ]; then
    if [ ! -s "$TARBALL" ]; then
        echo "❌ Error: $TARBALL was not produced." >&2
        exit 1
    fi
    echo "✅ Linux tarball for $TARGET_ARCH is in $OUT_DIR:"
    ls -l "$OUT_DIR"
    exit 0
fi

EXPECTED_ARTIFACTS=("$TARBALL")

# 2. AppImage (x86_64 only).
if [ "$TARGET_ARCH" = "x86_64" ]; then
    APPIMAGE="$OUT_DIR/ATBCmder-${APP_VERSION}-linux-x86_64.AppImage"
    APPDIR="$STAGE_DIR/ATBCmder.AppDir"
    echo "📦 $APPIMAGE"
    stage_bundle "$APPDIR" appimage
    install -m 0755 "$PACKAGING/AppRun" "$APPDIR/AppRun"
    install -m 0644 "$PACKAGING/atbcmder.desktop" "$APPDIR/atbcmder.desktop"
    install -m 0644 "$ICON_PNG" "$APPDIR/atbcmder.png"
    ln -sf atbcmder.png "$APPDIR/.DirIcon"
    ARCH=x86_64 "$APPIMAGETOOL" --no-appstream "$APPDIR" "$APPIMAGE"
    chmod 0755 "$APPIMAGE"
    EXPECTED_ARTIFACTS+=("$APPIMAGE")
fi

# 3 and 4. Debian and RPM packages share one staged tree; only the marker differs.
NFPM_CONFIG="$BUILD_DIR/nfpm.yaml"
sed "s#\./build/linux/stage/atbcmder#${STAGE_DIR}/atbcmder#" "$PACKAGING/nfpm.yaml" > "$NFPM_CONFIG"
stage_bundle "$STAGE_DIR/atbcmder" deb
DEB="$OUT_DIR/atbcmder_${APP_VERSION}_${DEB_ARCH}.deb"
echo "📦 $DEB"
"$NFPM" pkg --config "$NFPM_CONFIG" --packager deb --target "$DEB"
printf '%s\n' rpm > "$STAGE_DIR/atbcmder/install_source"
RPM="$OUT_DIR/atbcmder-${APP_VERSION}-1.${RPM_ARCH}.rpm"
echo "📦 $RPM"
"$NFPM" pkg --config "$NFPM_CONFIG" --packager rpm --target "$RPM"
EXPECTED_ARTIFACTS+=("$DEB" "$RPM")

# 5. AUR recipe pinned to the x86_64 tarball's checksum.
if [ "$TARGET_ARCH" = "x86_64" ]; then
    echo "📦 $OUT_DIR/PKGBUILD (+ .SRCINFO)"
    "$PY" "$PROJECT_ROOT/scripts/linux/render_aur_pkgbuild.py" \
        --version "$APP_VERSION" --tarball "$TARBALL" \
        --output "$OUT_DIR/PKGBUILD" --srcinfo-output "$OUT_DIR/.SRCINFO"
    EXPECTED_ARTIFACTS+=("$OUT_DIR/PKGBUILD" "$OUT_DIR/.SRCINFO")
fi

for artifact in "${EXPECTED_ARTIFACTS[@]}"; do
    if [ ! -s "$artifact" ]; then
        echo "❌ Error: $artifact was not produced." >&2
        exit 1
    fi
done
echo "✅ Linux packages are in $OUT_DIR:"
ls -l "$OUT_DIR"
