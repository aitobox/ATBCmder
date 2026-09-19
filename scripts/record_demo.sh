#!/usr/bin/env bash
# Quick launcher script for ATBCmder automated demo recording.
#
# Usage:
#   ./scripts/record_demo.sh                   # Standard run (English default, 5s countdown, 1080p)
#   ./scripts/record_demo.sh --lang zh_CN      # Chinese language mode
#   ./scripts/record_demo.sh --countdown 3     # 3-second countdown
#   ./scripts/record_demo.sh --no-countdown    # Immediate start
#   ./scripts/record_demo.sh --speed 1.5       # Slower playback
#   ./scripts/record_demo.sh --act 5           # Retake Act 5 only

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

export PYTHONPATH="$ROOT_DIR/src:$ROOT_DIR:$PYTHONPATH"

# Execute inside conda env ATBCmder
conda run -n ATBCmder python "$ROOT_DIR/scripts/record_demo.py" "$@"
