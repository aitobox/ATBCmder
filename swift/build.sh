#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="${SCRIPT_DIR}/ATBLicenseKit"
BUILD_DIR="${SCRIPT_DIR}/build"

echo "Building ATBLicenseKit for arm64 and x86_64 (macOS 12.0+)..."
cd "${PACKAGE_DIR}"
mkdir -p "${BUILD_DIR}"

echo "==> Building arm64 slice..."
swift build -c release --triple arm64-apple-macosx12.0 --scratch-path .build/arm64
ARM64_BIN="$(swift build -c release --triple arm64-apple-macosx12.0 --scratch-path .build/arm64 --show-bin-path)/libATBLicenseKit.dylib"

echo "==> Building x86_64 slice..."
swift build -c release --triple x86_64-apple-macosx12.0 --scratch-path .build/x86_64
X86_64_BIN="$(swift build -c release --triple x86_64-apple-macosx12.0 --scratch-path .build/x86_64 --show-bin-path)/libATBLicenseKit.dylib"

echo "==> Packaging Universal Binary (x86_64 + arm64)..."
lipo -create -output "${BUILD_DIR}/libATBLicenseKit.dylib" "${ARM64_BIN}" "${X86_64_BIN}"

echo "==> Validating architectures..."
lipo -info "${BUILD_DIR}/libATBLicenseKit.dylib"
echo "Universal dylib successfully built at ${BUILD_DIR}/libATBLicenseKit.dylib"
