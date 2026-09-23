#!/usr/bin/env bash
# Record screen operations while executing ATBCmder demo script
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

OUTPUT_VIDEO="${1:-$ROOT_DIR/renders/demo_speed10.mp4}"
mkdir -p "$(dirname "$OUTPUT_VIDEO")"

echo "=== Launching screen recording to $OUTPUT_VIDEO ==="
# Capture screen 0 at 30 fps using macOS VideoToolbox hardware encoder
ffmpeg -y -f avfoundation -capture_cursor 1 -r 30 -i "1:none" \
    -vf "scale=1920:1080" \
    -c:v h264_videotoolbox -b:v 12M -pix_fmt yuv420p \
    "$OUTPUT_VIDEO" &
FFMPEG_PID=$!

cleanup() {
    echo "=== Stopping screen recording (PID: $FFMPEG_PID) ==="
    kill -INT $FFMPEG_PID 2>/dev/null || true
    wait $FFMPEG_PID 2>/dev/null || true
    echo "=== Screen recording finalized ==="
}
trap cleanup EXIT INT TERM

# Allow ffmpeg device capture to initialize
sleep 1.5

echo "=== Executing ./scripts/record_demo.sh --speed 10 ==="
export ATBCMDER_DEMO_AUTO_EXIT=1
cd "$ROOT_DIR"
./scripts/record_demo.sh --speed 10

# Allow final frame buffer to flush
sleep 1.5
