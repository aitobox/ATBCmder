#!/usr/bin/env bash
# scripts/test_build_x86_dmg.sh: Standalone test script for packaging x86_64 DMG locally
set -eo pipefail

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$PROJECT_ROOT"

echo "=========================================="
echo "🧪 Testing x86_64 DMG Packaging"
echo "=========================================="

export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"
export LDFLAGS="${LDFLAGS:--Wl,-needed_framework,AppKit}"
export BUILD_WEBENGINE="0"

# Optional environment variables for signing/notarization if available
# export APPLE_ID="..."
# export APPLE_PASSWORD="..."
# export APPLE_TEAM_ID="..."

./scripts/ci/build_target.sh dmg x86_64 "$@"
