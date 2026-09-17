#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="${SCRIPT_DIR}/ATBLicenseKit"
SOURCES_DIR="${PACKAGE_DIR}/Sources/ATBLicenseKit"
BUILD_DIR="${SCRIPT_DIR}/build"
REQUESTED_ARCH="${1:-universal}"

echo "Building ATBLicenseKit for ${REQUESTED_ARCH} (macOS 12.0+)..."
mkdir -p "${BUILD_DIR}"
TMP_BUILD="${BUILD_DIR}/.tmp"
mkdir -p "${TMP_BUILD}"

SWIFT_SOURCES=("${SOURCES_DIR}"/*.swift)
FRAMEWORKS=(
    -framework Foundation
    -framework Security
    -framework IOKit
    -framework CryptoKit
    -framework StoreKit
)
INSTALL_NAME=(
    -Xlinker -install_name
    -Xlinker @rpath/libATBLicenseKit.dylib
)

# Resolve SDK path if available
SDK_PATH=$(xcrun --show-sdk-path 2>/dev/null || echo "")
SDK_FLAGS=()
if [ -n "$SDK_PATH" ]; then
    SDK_FLAGS=(-sdk "$SDK_PATH")
fi

compile_slice() {
    local arch="$1"
    local output="$2"
    echo "==> Building ${arch} slice with swiftc..."
    if swiftc -O -emit-library -module-name ATBLicenseKit \
        -target "${arch}-apple-macosx12.0" \
        "${SDK_FLAGS[@]}" \
        "${INSTALL_NAME[@]}" \
        "${FRAMEWORKS[@]}" \
        -o "${output}" \
        "${SWIFT_SOURCES[@]}"; then
        echo "    ✅ ${arch} slice built successfully."
        return 0
    else
        echo "    ❌ Failed to build ${arch} slice."
        return 1
    fi
}

ARM64_BIN="${TMP_BUILD}/libATBLicenseKit_arm64.dylib"
X86_64_BIN="${TMP_BUILD}/libATBLicenseKit_x86_64.dylib"
FINAL_BIN="${BUILD_DIR}/libATBLicenseKit.dylib"

ARM64_OK=0
X86_64_OK=0

case "$REQUESTED_ARCH" in
    arm64)
        if compile_slice "arm64" "${ARM64_BIN}"; then
            ARM64_OK=1
        fi
        ;;
    x86_64)
        if compile_slice "x86_64" "${X86_64_BIN}"; then
            X86_64_OK=1
        fi
        ;;
    *)
        if compile_slice "arm64" "${ARM64_BIN}"; then
            ARM64_OK=1
        fi
        if compile_slice "x86_64" "${X86_64_BIN}"; then
            X86_64_OK=1
        fi
        ;;
esac

if [ "$ARM64_OK" -eq 1 ] && [ "$X86_64_OK" -eq 1 ]; then
    echo "==> Packaging Universal Binary (x86_64 + arm64)..."
    lipo -create -output "${FINAL_BIN}" "${ARM64_BIN}" "${X86_64_BIN}"
elif [ "$ARM64_OK" -eq 1 ]; then
    echo "==> Using single-arch arm64 binary..."
    cp -a "${ARM64_BIN}" "${FINAL_BIN}"
elif [ "$X86_64_OK" -eq 1 ]; then
    echo "==> Using single-arch x86_64 binary..."
    cp -a "${X86_64_BIN}" "${FINAL_BIN}"
else
    echo "❌ Error: Failed to build requested architecture(s) for ATBLicenseKit!" >&2
    rm -rf "${TMP_BUILD}"
    exit 1
fi

echo "==> Validating architectures..."
lipo -info "${FINAL_BIN}"
rm -rf "${TMP_BUILD}"
echo "ATBLicenseKit dylib successfully built at ${FINAL_BIN}"

