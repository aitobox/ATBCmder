# Design Specification: StoreKit 2 In-App Purchase Compatibility for macOS 12 (Monterey)

## Overview

ATBCmder features a native licensing and In-App Purchase (IAP) subsystem powered by a native Swift dynamic library (`libATBLicenseKit.dylib`) communicating with Python via a C ABI (`ctypes`). 

Currently, `swift/ATBLicenseKit/Package.swift` specifies a minimum deployment target of `.macOS(.v13)` (macOS Ventura), preventing the dylib from loading on macOS 12 (Monterey) machines (such as Intel x86_64 legacy devices). On macOS 12, Python's `LicenseService` safely catches the dynamic link failure and defaults to a 90-day trial mode, but users cannot initiate or restore App Store in-app purchases directly within the app.

This specification details the architecture and implementation design to lower the deployment target of `ATBLicenseKit` to **`.macOS(.v12)`**, enabling native StoreKit 2 in-app purchases on macOS 12 without maintaining a secondary legacy StoreKit 1 codebase or altering the existing Python C ABI.

---

## Requirements & Constraints

1. **Native StoreKit 2 on macOS 12**:
   - StoreKit 2's core asynchronous APIs (`Product`, `Transaction.updates`, `product.purchase()`, `Transaction.currentEntitlements`, `AppStore.sync()`) were introduced by Apple in macOS 12.0. They must be utilized directly on macOS 12.
2. **Conditional API Gating for macOS 13+ Features**:
   - `AppTransaction.shared` (introduced in macOS 13.0 for retrieving the original app purchase date) must be conditionally guarded with `#available(macOS 13.0, *)`.
   - On macOS 12, a fallback mechanism must inspect `Bundle.main.appStoreReceiptURL` attributes or record the first-run installation timestamp.
3. **Dual-Architecture Universal Binary (x86_64 + arm64)**:
   - The build script `swift/build.sh` must cross-compile for both Intel (`x86_64-apple-macosx12.0`) and Apple Silicon (`arm64-apple-macosx12.0`) targets, merging them into a single fat binary via `lipo`.
4. **C ABI Stability**:
   - All exported C functions (`atb_check_license`, `atb_get_trial_days_remaining`, `atb_purchase`, `atb_restore`, `atb_refresh`) and callback signatures in `LicenseBridge.swift` must remain 100% unchanged.
5. **Zero Python Layer Regression**:
   - Existing UI (`PaywallDialog`, License Badge in toolbar, status bar) and `LicenseService` business logic must work seamlessly on both macOS 12 and macOS 13+ without special version branching in Python.

---

## Architecture & Code Changes

### 1. Swift Package Configuration (`swift/ATBLicenseKit/Package.swift`)

Lower the platform minimum requirement from `.v13` to `.v12`:

```swift
// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "ATBLicenseKit",
    platforms: [
        .macOS(.v12)
    ],
    products: [
        .library(
            name: "ATBLicenseKit",
            type: .dynamic,
            targets: ["ATBLicenseKit"]
        ),
    ],
    targets: [
        .target(
            name: "ATBLicenseKit",
            path: "Sources/ATBLicenseKit"
        ),
        .testTarget(
            name: "ATBLicenseKitTests",
            dependencies: ["ATBLicenseKit"],
            path: "Tests/ATBLicenseKitTests"
        ),
    ]
)
```

---

### 2. StoreKit Gating and Fallback (`swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift`)

In `LicenseChecker.refresh`, conditionally gate `AppTransaction.shared`:

```swift
// If install date is not recorded, initialize it
if keychain.readInstallDate() == nil {
    var serverDate = Date()
    if #available(macOS 13.0, *) {
        if let appTransaction = try? await AppTransaction.shared,
           case .verified(let signed) = appTransaction {
            serverDate = signed.originalPurchaseDate
        }
    } else {
        // macOS 12 fallback: check appStoreReceiptURL file creation date if present
        if let receiptURL = Bundle.main.appStoreReceiptURL,
           let attrs = try? FileManager.default.attributesOfItem(atPath: receiptURL.path),
           let creationDate = attrs[.creationDate] as? Date {
            serverDate = creationDate
        }
    }
    _ = keychain.writeInstallDate(serverDate)
}
```

All other StoreKit 2 operations remain intact:
- `Transaction.updates` background task listener.
- `Product.products(for: [productID])` query.
- `product.purchase()` in-app checkout dialog.
- `Transaction.currentEntitlements` and `AppStore.sync()` restoration.
- `KeychainStore` Security framework persistence.

---

### 3. Build Script Dual-Architecture Packaging (`swift/build.sh`)

Update `swift/build.sh` to compile release slices for both architectures targeting macOS 12.0 and bundle them using `lipo`:

```bash
#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="${SCRIPT_DIR}/ATBLicenseKit"
BUILD_DIR="${SCRIPT_DIR}/build"

echo "Building ATBLicenseKit for arm64 and x86_64 (macOS 12.0+)..."
cd "${PACKAGE_DIR}"

mkdir -p "${BUILD_DIR}"

# Build arm64 slice
echo "==> Building arm64 slice..."
swift build -c release --triple arm64-apple-macosx12.0
ARM64_BIN="$(swift build -c release --triple arm64-apple-macosx12.0 --show-bin-path)/libATBLicenseKit.dylib"

# Build x86_64 slice
echo "==> Building x86_64 slice..."
swift build -c release --triple x86_64-apple-macosx12.0
X86_64_BIN="$(swift build -c release --triple x86_64-apple-macosx12.0 --show-bin-path)/libATBLicenseKit.dylib"

# Combine into Universal Binary
echo "==> Creating Universal binary via lipo..."
lipo -create -output "${BUILD_DIR}/libATBLicenseKit.dylib" "${ARM64_BIN}" "${X86_64_BIN}"

# Verify architectures
lipo -info "${BUILD_DIR}/libATBLicenseKit.dylib"
echo "Universal dylib successfully built at ${BUILD_DIR}/libATBLicenseKit.dylib"
```

---

## Verification Plan

### Automated Tests
1. **Swift Unit Tests**:
   - Run `swift test` in `swift/ATBLicenseKit` to verify KeychainStore and LicenseChecker tests pass on macOS 12 deployment target.
2. **Mach-O Architecture Verification**:
   - Run `lipo -info swift/build/libATBLicenseKit.dylib` to verify both `arm64` and `x86_64` Mach-O slices are present.
   - Run `otool -l swift/build/libATBLicenseKit.dylib | grep -A 4 LC_BUILD_VERSION` to verify `minos 12.0` on both slices.
3. **Python Integration Tests**:
   - Run `pytest tests/test_license_service.py` to confirm that `ctypes.CDLL` loads `libATBLicenseKit.dylib` and all licensing state transitions work smoothly.
4. **Full Test Suite**:
   - Run `pytest tests/` to confirm 100% passing test suite across all modules.
