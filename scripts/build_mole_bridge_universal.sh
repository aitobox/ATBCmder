#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="${1:-${HOME}/.local/share/atbcmder/bin}"
mkdir -p "$TARGET_DIR"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Building mole-bridge for darwin/arm64..."
(cd "$ROOT_DIR/mole-bridge" && GOOS=darwin GOARCH=arm64 go build -ldflags="-s -w" -o "$TMP_DIR/mole-bridge-arm64" .)

echo "Building mole-bridge for darwin/amd64..."
(cd "$ROOT_DIR/mole-bridge" && GOOS=darwin GOARCH=amd64 go build -ldflags="-s -w" -o "$TMP_DIR/mole-bridge-amd64" .)

OUTPUT_BIN="$TARGET_DIR/mole-bridge"
echo "Packaging universal binary using lipo..."
lipo -create -output "$OUTPUT_BIN" "$TMP_DIR/mole-bridge-arm64" "$TMP_DIR/mole-bridge-amd64"
chmod +x "$OUTPUT_BIN"

echo "Successfully built universal mole-bridge at $OUTPUT_BIN"
file "$OUTPUT_BIN"
