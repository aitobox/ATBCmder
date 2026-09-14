#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="${SCRIPT_DIR}/ATBLicenseKit"
BUILD_DIR="${SCRIPT_DIR}/build"

echo "Building ATBLicenseKit in release mode..."
cd "${PACKAGE_DIR}"
swift build -c release

mkdir -p "${BUILD_DIR}"
DYLIB_PATH="$(swift build -c release --show-bin-path)/libATBLicenseKit.dylib"
cp "${DYLIB_PATH}" "${BUILD_DIR}/libATBLicenseKit.dylib"
echo "Built dylib copied to ${BUILD_DIR}/libATBLicenseKit.dylib"
