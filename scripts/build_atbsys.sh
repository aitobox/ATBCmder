#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${HOME}/.local/share/atbcmder/bin"
SRC_DIR="$ROOT_DIR/src/atbsys-bridge"
mkdir -p "$BUILD_DIR"

# Build atomically; a failed compiler must leave the previous installation intact.
if [ "$(uname -s)" = "Darwin" ]; then
    "${PYTHON_BIN:-python3}" "$ROOT_DIR/scripts/build_atbsys_bridge.py" --arch "$(uname -m)" --output "$BUILD_DIR/atbsys"
else
    STAGE=$(mktemp -d "$BUILD_DIR/.atbsys-build.XXXXXX")
    trap 'rm -rf "$STAGE"' EXIT
    export GOTOOLCHAIN="${GOTOOLCHAIN:-go$(tr -d '[:space:]' < "$SRC_DIR/.go-version")}"
    export GOWORK=off
    (cd "$SRC_DIR" && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o "$STAGE/atbsys" .)
    chmod 755 "$STAGE/atbsys"
    mv -f "$STAGE/atbsys" "$BUILD_DIR/atbsys"
    rmdir "$STAGE"
    trap - EXIT
fi
ln -sf atbsys "$BUILD_DIR/mole-bridge"

# Development discovery uses the repository copy before the user installation.
mkdir -p "$SRC_DIR/bin"
REPO_STAGE=$(mktemp "$SRC_DIR/bin/.atbsys.XXXXXX")
trap 'rm -f "$REPO_STAGE"' EXIT
cp "$BUILD_DIR/atbsys" "$REPO_STAGE"
chmod 755 "$REPO_STAGE"
mv -f "$REPO_STAGE" "$SRC_DIR/bin/atbsys"
ln -sf atbsys "$SRC_DIR/bin/mole-bridge"
echo "Built current bridge at $BUILD_DIR/atbsys and $SRC_DIR/bin/atbsys"
