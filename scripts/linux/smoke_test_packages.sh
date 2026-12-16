#!/bin/bash
# Install and start each Linux package format inside a clean distribution container.
#
# Usage: scripts/linux/smoke_test_packages.sh <artifact_dir> <format>...
#   formats: deb, rpm-dnf, rpm-zypper, appimage, tarball
#
# For each format: install or unpack it, check "--version", the install_source marker and
# the license files, then run the headless bundle self-check (--smoke-test) with the offscreen platform.

set -euo pipefail

ARTIFACT_DIR=$(cd "${1:?Usage: $0 <artifact_dir> <format>...}" && pwd)
shift
export QT_QPA_PLATFORM=offscreen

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

for format in "$@"; do
    echo "=== $format ==="
    case "$format" in
        deb)
            apt-get update
            DEBIAN_FRONTEND=noninteractive apt-get install -y "$(one 'atbcmder_*_amd64.deb')"
            check_system_install deb
            ;;
        rpm-dnf)
            dnf install -y "$(one 'atbcmder-*.x86_64.rpm')"
            check_system_install rpm
            ;;
        rpm-zypper)
            zypper --non-interactive install --allow-unsigned-rpm "$(one 'atbcmder-*.x86_64.rpm')"
            check_system_install rpm
            ;;
        appimage)
            appimage=$(one 'ATBCmder-*-x86_64.AppImage')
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
            tarball=$(one 'ATBCmder-*-linux-x86_64.tar.gz')
            work=$(mktemp -d)
            tar -xzf "$tarball" -C "$work"
            top=$(basename "$tarball" .tar.gz)
            check_run "$work/$top/ATBCmder"
            expect_marker "$work/$top/install_source" tarball
            test -f "$work/$top/LICENSE"
            test -f "$work/$top/LICENSE-COMMERCIAL.md"
            ;;
        *)
            echo "❌ Unknown format: $format" >&2
            exit 1
            ;;
    esac
    echo "✅ $format passed"
done
