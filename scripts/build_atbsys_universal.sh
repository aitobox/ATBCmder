#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="${1:-${HOME}/.local/share/atbcmder/bin}"
mkdir -p "$TARGET_DIR"
"${PYTHON_BIN:-python3}" "$ROOT_DIR/scripts/build_atbsys_bridge.py" --arch universal --output "$TARGET_DIR/atbsys"
ln -sf atbsys "$TARGET_DIR/mole-bridge"
echo "Built universal bridge at $TARGET_DIR/atbsys"
