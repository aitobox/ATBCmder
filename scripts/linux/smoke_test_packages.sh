#!/bin/bash
# Install and start each Linux package format inside a clean distribution container.
#
# Usage: scripts/linux/smoke_test_packages.sh <artifact_dir> <format>...
#   formats: deb, rpm-dnf, rpm-zypper, appimage, tarball, tarball-clean
#
# For each format: install or unpack it, check "--version", the install_source marker and
# the license files, then run the headless bundle self-check (--smoke-test) with the offscreen platform.
#
# tarball-clean tests the portable tarball the way a user meets it: in a fresh container with
# only the bare desktop runtime installed (never a .deb/.rpm and never libxcb-cursor), it checks
# bin/atbcmder directly and through a symlink, ./ATBCmder, ./atbsys, README.txt, and that ldd
# finds every library of ATBCmder and Qt's xcb plugin.
#
# Env: TARGET_ARCH (x86_64 | arm64, default: this machine) picks the tarball to test;
#      SMOKE_LINK_DIR (default /usr/local/bin) is where the launcher symlink goes.

set -euo pipefail

ARTIFACT_DIR=$(cd "${1:?Usage: $0 <artifact_dir> <format>...}" && pwd)
shift
export QT_QPA_PLATFORM=offscreen
export LANG="${LANG:-C.UTF-8}"
export LC_ALL="${LC_ALL:-C.UTF-8}"
export PYTHONUTF8=1

RAW_ARCH="${TARGET_ARCH:-$(uname -m)}"
case "$RAW_ARCH" in
    x86_64|amd64)
        TARGET_ARCH=x86_64
        DEB_ARCH=amd64
        RPM_ARCH=x86_64
        ;;
    aarch64|arm64)
        TARGET_ARCH=arm64
        DEB_ARCH=arm64
        RPM_ARCH=aarch64
        ;;
    *)
        echo "❌ TARGET_ARCH must be x86_64 or arm64, got '$RAW_ARCH'." >&2
        exit 1
        ;;
esac

one() {
    local pattern="$1" matches
    matches=( "$ARTIFACT_DIR"/$pattern )
    if [ "${#matches[@]}" -ne 1 ] || [ ! -f "${matches[0]}" ]; then
        echo "❌ Expected exactly one $pattern in $ARTIFACT_DIR." >&2
        exit 1
    fi
    printf '%s\n' "${matches[0]}"
}

expect_marker() {
    local file="$1" expected="$2" actual
    actual=$(tr -d '[:space:]' < "$file")
    if [ "$actual" != "$expected" ]; then
        echo "❌ $file says '$actual', expected '$expected'." >&2
        exit 1
    fi
}

check_run() {
    local exe="$1"
    "$exe" --version | tee /tmp/atbcmder-version.txt
    grep -q "ATBCmder" /tmp/atbcmder-version.txt
    "$exe" --smoke-test
}

check_system_install() {
    local expected="$1"
    check_run atbcmder
    test -f /usr/share/licenses/atbcmder/LICENSE
    test -f /usr/share/licenses/atbcmder/LICENSE-COMMERCIAL.md
    test -f /usr/share/applications/atbcmder.desktop
    expect_marker /opt/atbcmder/install_source "$expected"
}

# Redirect archived Debian 11 bullseye-security to archive.debian.org (LTS ended).
apt_update_clean() {
    if [ -f /etc/apt/sources.list ] && grep -q 'bullseye-security' /etc/apt/sources.list; then
        sed -i 's|http://deb.debian.org/debian-security|http://archive.debian.org/debian-security|g' /etc/apt/sources.list
        apt-get -o Acquire::Check-Valid-Until=false update
    else
        apt-get update
    fi
}

# Install only what every desktop distribution already has; the tarball must bring the rest.
install_bare_desktop_runtime() {
    if command -v apt-get >/dev/null 2>&1; then
        apt_update_clean
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
            libegl1 libgl1 libfontconfig1 libdbus-1-3 libxkbcommon0 libxkbcommon-x11-0 libglib2.0-0 \
            libgssapi-krb5-2 libpulse0 libxcb-randr0 libxcb-render0 libxcb-shm0 \
            tar gzip
    elif command -v dnf >/dev/null 2>&1; then
        dnf install -y --setopt=install_weak_deps=False \
            mesa-libEGL mesa-libGL fontconfig dbus-libs libxkbcommon libxkbcommon-x11 glib2 \
            krb5-libs pulseaudio-libs \
            tar gzip findutils
    else
        echo "❌ No apt-get or dnf to install the desktop runtime with." >&2
        exit 1
    fi
    # The tarball bundles libxcb-cursor; the test means nothing if the host has it too.
    # grep reads all input (no -q) so pipefail never sees ldconfig die of SIGPIPE.
    if ldconfig -p 2>/dev/null | grep 'libxcb-cursor\.so\.0' >/dev/null; then
        echo "❌ libxcb-cursor.so.0 is installed on this host; the clean tarball test needs it absent." >&2
        exit 1
    fi
}

# Fail when ldd cannot resolve a library of the given ELF file.
check_ldd() {
    local file="$1" missing
    missing=$(ldd "$file" 2>&1 | grep 'not found' || true)
    if [ -n "$missing" ]; then
        echo "❌ $file has unresolved libraries:" >&2
        echo "$missing" >&2
        exit 1
    fi
    echo "   -> ldd resolves every library of $file"
}

check_portable_tarball() {
    local tarball work top app link_dir plugin found_plugin=0
    tarball=$(one "ATBCmder-*-linux-${TARGET_ARCH}.tar.gz")
    work=$(mktemp -d)
    tar -xzf "$tarball" -C "$work"
    top=$(basename "$tarball" .tar.gz)
    app="$work/$top"

    test -x "$app/bin/atbcmder"
    check_run "$app/bin/atbcmder"
    # The launcher must work through a symlink placed anywhere on PATH.
    link_dir="${SMOKE_LINK_DIR:-/usr/local/bin}"
    if [ ! -w "$link_dir" ]; then
        link_dir="$work/link-bin"
        mkdir -p "$link_dir"
    fi
    ln -sf "$app/bin/atbcmder" "$link_dir/atbcmder"
    "$link_dir/atbcmder" --version | grep "ATBCmder" >/dev/null
    "$app/ATBCmder" --version | grep "ATBCmder" >/dev/null
    "$app/atbsys" --version

    expect_marker "$app/install_source" tarball
    test -f "$app/LICENSE"
    test -f "$app/LICENSE-COMMERCIAL.md"
    grep -q "glibc >=" "$app/README.txt"

    check_ldd "$app/ATBCmder"
    while IFS= read -r -d '' plugin; do
        found_plugin=1
        check_ldd "$plugin"
    done < <(find "$app" -name 'libqxcb.so' -type f -print0)
    if [ "$found_plugin" -ne 1 ]; then
        echo "❌ Qt's xcb platform plugin (libqxcb.so) is missing from $top." >&2
        exit 1
    fi
}

for format in "$@"; do
    echo "=== $format ==="
    case "$format" in
        deb)
            apt_update_clean
            DEBIAN_FRONTEND=noninteractive apt-get install -y "$(one "atbcmder_*_${DEB_ARCH}.deb")"
            check_system_install deb
            ;;
        rpm-dnf)
            dnf install -y "$(one "atbcmder-*.${RPM_ARCH}.rpm")"
            check_system_install rpm
            ;;
        rpm-zypper)
            rpm_pkg=$(one "atbcmder-*.${RPM_ARCH}.rpm")
            zypper_ok=0
            for attempt in 1 2 3 4 5; do
                if [ "$attempt" -gt 1 ]; then
                    zypper --non-interactive clean --metadata >/dev/null 2>&1 || true
                fi
                if zypper --non-interactive install --allow-unsigned-rpm "$rpm_pkg"; then
                    zypper_ok=1
                    break
                fi
                echo "zypper install failed (attempt ${attempt}/5); retrying in 10s..." >&2
                sleep 10
            done
            [ "$zypper_ok" -eq 1 ]
            check_system_install rpm
            ;;
        appimage)
            appimage=$(one 'ATBCmder-*-linux-x86_64.AppImage')
            chmod +x "$appimage"
            "$appimage" --appimage-extract-and-run --version
            "$appimage" --appimage-extract-and-run --smoke-test
            work=$(mktemp -d)
            (cd "$work" && "$appimage" --appimage-extract >/dev/null)
            expect_marker "$work/squashfs-root/install_source" appimage
            test -f "$work/squashfs-root/LICENSE"
            test -f "$work/squashfs-root/LICENSE-COMMERCIAL.md"
            ;;
        tarball)
            check_portable_tarball
            ;;
        tarball-clean)
            install_bare_desktop_runtime
            check_portable_tarball
            ;;
        *)
            echo "❌ Unknown format: $format" >&2
            exit 1
            ;;
    esac
    echo "✅ $format passed"
done
