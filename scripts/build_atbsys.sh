#!/usr/bin/env bash
set -eo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${HOME}/.local/share/atbcmder/bin"
mkdir -p "$BUILD_DIR"

if ! command -v go >/dev/null 2>&1; then
    for candidate in /usr/local/go/bin/go /opt/homebrew/bin/go /usr/local/bin/go; do
        if [ -x "$candidate" ]; then
            export PATH="$(dirname "$candidate"):$PATH"
            break
        fi
    done
fi

if ! command -v go >/dev/null 2>&1; then
    echo "❌ Error: 'go' binary not found in PATH or standard locations." >&2
    exit 1
fi

if [ -d "$ROOT_DIR/src/atbsys-bridge" ]; then
    SRC_DIR="$ROOT_DIR/src/atbsys-bridge"
else
    SRC_DIR="$ROOT_DIR/atbsys-bridge"
fi

echo "Compiling atbsys bridge from $SRC_DIR..."
rm -f "$BUILD_DIR/atbsys" "$BUILD_DIR/mole-bridge"
(cd "$SRC_DIR" && go build -ldflags="-s -w" -o "$BUILD_DIR/atbsys" .)
chmod 755 "$BUILD_DIR/atbsys"
ln -sf atbsys "$BUILD_DIR/mole-bridge"

# Also place in repo src/atbsys-bridge/bin for immediate local discovery
mkdir -p "$SRC_DIR/bin"
cp -a "$BUILD_DIR/atbsys" "$SRC_DIR/bin/atbsys"
chmod 755 "$SRC_DIR/bin/atbsys"
ln -sf atbsys "$SRC_DIR/bin/mole-bridge"

echo "✅ Built atbsys at $BUILD_DIR/atbsys and $SRC_DIR/bin/atbsys"
file "$BUILD_DIR/atbsys"

