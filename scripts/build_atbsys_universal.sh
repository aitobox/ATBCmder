#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="${1:-${HOME}/.local/share/atbcmder/bin}"
mkdir -p "$TARGET_DIR"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

SRC_DIR="$ROOT_DIR/src/atbsys-bridge"
if [ ! -d "$SRC_DIR" ]; then
    SRC_DIR="$ROOT_DIR/atbsys-bridge"
fi

echo "Building atbsys for darwin/arm64..."
(cd "$SRC_DIR" && GOOS=darwin GOARCH=arm64 go build -ldflags="-s -w" -o "$TMP_DIR/atbsys-arm64" .)

echo "Building atbsys for darwin/amd64..."
(cd "$SRC_DIR" && GOOS=darwin GOARCH=amd64 go build -ldflags="-s -w" -o "$TMP_DIR/atbsys-amd64" .)

OUTPUT_BIN="$TARGET_DIR/atbsys"
echo "Packaging universal binary using lipo..."
lipo -create -output "$OUTPUT_BIN" "$TMP_DIR/atbsys-arm64" "$TMP_DIR/atbsys-amd64"
chmod +x "$OUTPUT_BIN"

echo "Successfully built universal atbsys at $OUTPUT_BIN"
file "$OUTPUT_BIN"
