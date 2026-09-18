#!/usr/bin/env bash
set -e
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${HOME}/.local/share/atbcmder/bin"
mkdir -p "$BUILD_DIR"
if [ -d "$ROOT_DIR/src/atbsys-bridge" ]; then
    cd "$ROOT_DIR/src/atbsys-bridge"
else
    cd "$ROOT_DIR/atbsys-bridge"
fi
go build -ldflags="-s -w" -o "$BUILD_DIR/atbsys" .
echo "Built atbsys at $BUILD_DIR/atbsys"
