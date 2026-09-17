#!/usr/bin/env bash
set -e
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${HOME}/.local/share/atbcmder/bin"
mkdir -p "$BUILD_DIR"
cd "$ROOT_DIR/mole-bridge"
go build -ldflags="-s -w" -o "$BUILD_DIR/mole-bridge" .
echo "Built mole-bridge at $BUILD_DIR/mole-bridge"
