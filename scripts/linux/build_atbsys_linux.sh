#!/bin/bash
# Build the atbsys system bridge as a static Linux executable at build/linux/atbsys.
#
# Usage: scripts/linux/build_atbsys_linux.sh
# Env:   GOARCH (default amd64), LINUX_BUILD_DIR (default build/linux),
#        GOTOOLCHAIN (default: the version in src/atbsys-bridge/.go-version)

set -euo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
BRIDGE_DIR="$PROJECT_ROOT/src/atbsys-bridge"
BUILD_DIR="${LINUX_BUILD_DIR:-$PROJECT_ROOT/build/linux}"
TARGET_ARCH="${GOARCH:-amd64}"
OUTPUT="$BUILD_DIR/atbsys"

mkdir -p "$BUILD_DIR"
export GOTOOLCHAIN="${GOTOOLCHAIN:-go$(tr -d '[:space:]' < "$BRIDGE_DIR/.go-version")}"
export GOWORK=off

echo "🔨 Building atbsys for linux/$TARGET_ARCH with $GOTOOLCHAIN..."
(
    cd "$BRIDGE_DIR"
    CGO_ENABLED=0 GOOS=linux GOARCH="$TARGET_ARCH" \
        go build -trimpath -ldflags="-s -w" -buildvcs=false -o "$OUTPUT" .
)
chmod 0755 "$OUTPUT"

# The bridge must run on every distribution we ship to, so it may not link libc.
if command -v file >/dev/null 2>&1; then
    INFO=$(file -b "$OUTPUT")
    echo "   -> $INFO"
    case "$INFO" in
        ELF*statically\ linked*|ELF*static-pie\ linked*) ;;
        *) echo "❌ Error: $OUTPUT is not a static ELF executable." >&2; exit 1 ;;
    esac
fi

if [ "$TARGET_ARCH" = "$(go env GOHOSTARCH)" ]; then
    "$OUTPUT" --version
fi
echo "✅ atbsys built at $OUTPUT"
