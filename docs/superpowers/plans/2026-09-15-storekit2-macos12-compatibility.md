# StoreKit 2 macOS 12 Compatibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lower ATBCmder's native licensing Swift dylib (`libATBLicenseKit.dylib`) minimum deployment target to macOS 12.0 (Monterey), enabling StoreKit 2 in-app purchases on both Intel and Apple Silicon Macs running macOS 12+.

**Architecture:** Update `Package.swift` deployment platform to `.macOS(.v12)`, guard macOS 13-only `AppTransaction.shared` with `#available(macOS 13.0, *)` and fallback to receipt creation date, and enhance `swift/build.sh` to compile Universal 2 (x86_64 + arm64) binaries via `lipo`. Existing Python C ABI and Qt UI remain unchanged.

**Tech Stack:** Swift 5.9+, StoreKit 2, lipo, ctypes, PySide6, pytest.

**Spec:** `docs/superpowers/specs/2026-09-15-storekit2-macos12-compatibility-design.md`

## Global Constraints

- Minimum macOS deployment target: `12.0` (`x86_64-apple-macosx12.0` and `arm64-apple-macosx12.0`).
- No modifications to C ABI function names or parameter signatures in `LicenseBridge.swift`.
- No modifications required in Python `LicenseService` business logic.
- All existing 1,721 pytest tests must continue passing.

---

### Task 1: Swift Package Configuration & AppTransaction Gating

**Files:**
- Modify: `swift/ATBLicenseKit/Package.swift:6-8`
- Modify: `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift:138-148`
- Test: `swift/ATBLicenseKit/Tests/ATBLicenseKitTests/LicenseCheckerTests.swift`

**Interfaces:**
- Consumes: `AppTransaction.shared` (macOS 13+ only), `Bundle.main.appStoreReceiptURL` (macOS 12+ fallback)
- Produces: `LicenseChecker` compiled with macOS 12.0 deployment target

- [ ] **Step 1: Check existing Swift tests**

Run:
```bash
cd swift/ATBLicenseKit && swift test
```
Expected: PASS

- [ ] **Step 2: Update Package.swift platform to macOS 12**

In `swift/ATBLicenseKit/Package.swift`, change:
```swift
    platforms: [
        .macOS(.v13)
    ],
```
to:
```swift
    platforms: [
        .macOS(.v12)
    ],
```

- [ ] **Step 3: Update LicenseChecker.swift with #available check**

In `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift`, replace lines 138-148 with:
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
                    if let receiptURL = Bundle.main.appStoreReceiptURL,
                       let attrs = try? FileManager.default.attributesOfItem(atPath: receiptURL.path),
                       let creationDate = attrs[.creationDate] as? Date {
                        serverDate = creationDate
                    }
                }
                _ = keychain.writeInstallDate(serverDate)
            }
```

- [ ] **Step 4: Run Swift test suite to verify compilation and tests**

Run:
```bash
cd swift/ATBLicenseKit && swift test
```
Expected: All Swift tests pass targeting macOS 12.

- [ ] **Step 5: Commit changes**

```bash
git add swift/ATBLicenseKit/Package.swift swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift
git commit -m "feat(licensing): lower ATBLicenseKit deployment target to macOS 12"
```

---

### Task 2: Build Script Dual-Architecture Universal Binary (x86_64 + arm64)

**Files:**
- Modify: `swift/build.sh`

**Interfaces:**
- Consumes: `swift build --triple arm64-apple-macosx12.0`, `swift build --triple x86_64-apple-macosx12.0`, `lipo`
- Produces: `swift/build/libATBLicenseKit.dylib` (Universal Mach-O binary containing arm64 and x86_64 slices with minos 12.0)

- [ ] **Step 1: Update swift/build.sh for multi-architecture cross-compilation**

Update `swift/build.sh` to:
```bash
#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="${SCRIPT_DIR}/ATBLicenseKit"
BUILD_DIR="${SCRIPT_DIR}/build"

echo "Building ATBLicenseKit for arm64 and x86_64 (macOS 12.0+)..."
cd "${PACKAGE_DIR}"
mkdir -p "${BUILD_DIR}"

echo "==> Building arm64 slice..."
swift build -c release --triple arm64-apple-macosx12.0
ARM64_BIN="$(swift build -c release --triple arm64-apple-macosx12.0 --show-bin-path)/libATBLicenseKit.dylib"

echo "==> Building x86_64 slice..."
swift build -c release --triple x86_64-apple-macosx12.0
X86_64_BIN="$(swift build -c release --triple x86_64-apple-macosx12.0 --show-bin-path)/libATBLicenseKit.dylib"

echo "==> Packaging Universal Binary (x86_64 + arm64)..."
lipo -create -output "${BUILD_DIR}/libATBLicenseKit.dylib" "${ARM64_BIN}" "${X86_64_BIN}"

echo "==> Validating architectures..."
lipo -info "${BUILD_DIR}/libATBLicenseKit.dylib"
echo "Universal dylib successfully built at ${BUILD_DIR}/libATBLicenseKit.dylib"
```

- [ ] **Step 2: Run build.sh to generate universal dylib**

Run:
```bash
./swift/build.sh
```
Expected: Successful compilation of both slices and lipo output showing `Architectures in the fat file: swift/build/libATBLicenseKit.dylib are: arm64 x86_64`.

- [ ] **Step 3: Verify Mach-O minos header**

Run:
```bash
otool -l swift/build/libATBLicenseKit.dylib | grep -A 4 LC_BUILD_VERSION
```
Expected: `minos 12.0` present for both architecture slices.

- [ ] **Step 4: Commit build script**

```bash
git add swift/build.sh
git commit -m "build(licensing): compile universal binary (x86_64 + arm64) for macOS 12+"
```

---

### Task 3: Python LicenseService Integration & Full Regression Verification

**Files:**
- Test: `tests/test_license_service.py`
- Source: `src/atbcmder/core/license_service.py`

**Interfaces:**
- Consumes: `swift/build/libATBLicenseKit.dylib`
- Produces: Verified Python `LicenseService` loading and state management

- [ ] **Step 1: Run license_service tests against new universal dylib**

Run:
```bash
PYTHONPATH=src conda run -n ATBCmder pytest tests/test_license_service.py -v
```
Expected: All tests pass including `test_license_service_load_real_dylib` and `test_license_service_days_remaining_real_dylib`.

- [ ] **Step 2: Test simulated macOS 12 loading via Python ctypes**

Run:
```bash
conda run -n ATBCmder python -c '
import ctypes
from atbcmder.core.license_service import LicenseService
service = LicenseService("swift/build/libATBLicenseKit.dylib")
print("Native lib loaded:", service._lib is not None)
assert service._lib is not None
print("Current state:", service.current_state)
print("Days remaining:", service.days_remaining())
'
```
Expected: `Native lib loaded: True`, with integer trial days.

- [ ] **Step 3: Run full test suite for regression verification**

Run:
```bash
PYTHONPATH=src conda run -n ATBCmder pytest tests/
```
Expected: All 1,721+ tests pass.

- [ ] **Step 4: Commit any test adjustments or final verification marks**

```bash
git status
```
Expected: Clean working tree.
