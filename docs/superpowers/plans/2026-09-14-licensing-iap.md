# App Store IAP Licensing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Mac App Store IAP licensing module with 90-day free trial, non-locking expiration prompts, and StoreKit 2 lifetime purchase support.

**Architecture:** Native Swift dylib (`ATBLicenseKit`) manages StoreKit 2 transactions and Keychain persistence, exposing a clean C ABI. Python `LicenseService` loads the dylib via `ctypes` (with graceful fallback for non-packaged/dev environments), manages licensing state machines, and drives Qt UI elements (`PaywallDialog` and status bar badge).

**Tech Stack:** Swift 5.9+ (StoreKit 2, Security framework), Python 3.12, PySide6 (Qt6), ctypes, pytest.

**Spec:** `docs/tasks/30_licensing_iap.md`

## Global Constraints

- Platform: macOS (darwin) primary target; graceful fallback on Linux/Windows/dev.
- Zero external dependencies: Swift module uses only Apple system frameworks; Python uses only standard library `ctypes` and existing `PySide6`.
- Trial Duration: 90 days from initial receipt install timestamp.
- Behavior on expiry: Non-blocking dialog on launch + persistent status bar badge. No feature lockout.
- i18n: All user-facing strings must use `i18n.tr()` or Qt translation patterns.
- Testing: Python unit tests run with `PYTHONPATH=src conda run -n ATBCmder pytest tests/`. Swift tests run with `swift test`.

---

### Task 1: Swift ATBLicenseKit Package & KeychainStore

**Files:**
- Create: `swift/ATBLicenseKit/Package.swift`
- Create: `swift/ATBLicenseKit/Sources/ATBLicenseKit/KeychainStore.swift`
- Create: `swift/ATBLicenseKit/Tests/ATBLicenseKitTests/KeychainStoreTests.swift`
- Create: `swift/build.sh`

**Interfaces:**
- Consumes: macOS Security framework (`SecItemCopyMatching`, `SecItemAdd`, `SecItemUpdate`).
- Produces: `KeychainStore` class:
  - `KeychainStore.shared.readInstallDate() -> Date?`
  - `KeychainStore.shared.writeInstallDate(_ date: Date) -> Bool` (write-once)
  - `KeychainStore.shared.readLicensed() -> Bool`
  - `KeychainStore.shared.writeLicensed(_ licensed: Bool) -> Bool`

- [ ] **Step 1: Create Swift Package structure and write failing test**

Create `swift/ATBLicenseKit/Package.swift`:
```swift
// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "ATBLicenseKit",
    platforms: [
        .macOS(.v13)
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

Create `swift/ATBLicenseKit/Tests/ATBLicenseKitTests/KeychainStoreTests.swift`:
```swift
import XCTest
@testable import ATBLicenseKit

final class KeychainStoreTests: XCTestCase {
    override func setUp() {
        super.setUp()
        KeychainStore.shared.clearForTesting()
    }

    override func tearDown() {
        KeychainStore.shared.clearForTesting()
        super.tearDown()
    }

    func testWriteAndReadInstallDate() {
        XCTAssertNil(KeychainStore.shared.readInstallDate())
        let now = Date()
        let success = KeychainStore.shared.writeInstallDate(now)
        XCTAssertTrue(success)

        guard let readDate = KeychainStore.shared.readInstallDate() else {
            XCTFail("Failed to read back install date")
            return
        }
        XCTAssertEqual(floor(now.timeIntervalSince1970), floor(readDate.timeIntervalSince1970))
    }

    func testInstallDateIsWriteOnce() {
        let date1 = Date(timeIntervalSince1970: 1000000)
        let date2 = Date(timeIntervalSince1970: 2000000)

        XCTAssertTrue(KeychainStore.shared.writeInstallDate(date1))
        // Attempting to overwrite should return false or keep original date
        _ = KeychainStore.shared.writeInstallDate(date2)

        let current = KeychainStore.shared.readInstallDate()
        XCTAssertEqual(floor(current?.timeIntervalSince1970 ?? 0), 1000000)
    }

    func testWriteAndReadLicensedState() {
        XCTAssertFalse(KeychainStore.shared.readLicensed())
        XCTAssertTrue(KeychainStore.shared.writeLicensed(true))
        XCTAssertTrue(KeychainStore.shared.readLicensed())
    }
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd swift/ATBLicenseKit && swift test`
Expected: FAIL due to missing `KeychainStore`.

- [ ] **Step 3: Implement KeychainStore**

Create `swift/ATBLicenseKit/Sources/ATBLicenseKit/KeychainStore.swift`:
```swift
import Foundation
import Security

public final class KeychainStore {
    public static let shared = KeychainStore()

    private let service = "com.aitobox.atbcmder.license"
    private let installDateKey = "com.aitobox.atbcmder.install_date"
    private let licensedKey = "com.aitobox.atbcmder.licensed"

    private let isoFormatter: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    private init() {}

    public func readInstallDate() -> Date? {
        guard let string = readString(key: installDateKey) else { return nil }
        return isoFormatter.date(from: string)
    }

    public func writeInstallDate(_ date: Date) -> Bool {
        if readInstallDate() != nil {
            return false // Write-once protection
        }
        let dateString = isoFormatter.string(from: date)
        return saveString(key: installDateKey, value: dateString)
    }

    public func readLicensed() -> Bool {
        return readString(key: licensedKey) == "1"
    }

    public func writeLicensed(_ licensed: Bool) -> Bool {
        let value = licensed ? "1" : "0"
        return saveString(key: licensedKey, value: value)
    }

    private func saveString(key: String, value: String) -> Bool {
        guard let data = value.data(using: .utf8) else { return false }

        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock,
            kSecAttrSynchronizable as String: kCFBooleanFalse!
        ]

        SecItemDelete(query as CFDictionary)
        let status = SecItemAdd(query as CFDictionary, nil)
        return status == errSecSuccess
    }

    private func readString(key: String) -> String? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
            kSecReturnData as String: kCFBooleanTrue!,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]

        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        guard status == errSecSuccess, let data = item as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    public func clearForTesting() {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service
        ]
        SecItemDelete(query as CFDictionary)
    }
}
```

Create `swift/build.sh`:
```bash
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
```
Make executable: `chmod +x swift/build.sh`

- [ ] **Step 4: Run test to verify it passes**

Run: `cd swift/ATBLicenseKit && swift test`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add swift/ATBLicenseKit swift/build.sh
git commit -m "feat(license): add Swift package structure and KeychainStore with tests"
```

---

### Task 2: StoreKit 2 Integration & C ABI Export

**Files:**
- Create: `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift`
- Create: `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseBridge.swift`
- Create: `swift/ATBLicenseKit/Tests/ATBLicenseKitTests/LicenseCheckerTests.swift`

**Interfaces:**
- Consumes: StoreKit 2 (`Product`, `Transaction`), `KeychainStore`.
- Produces: C ABI exports:
  - `int atb_check_license(void)` -> `0=UNKNOWN, 1=TRIAL_ACTIVE, 2=TRIAL_EXPIRED, 3=LICENSED`
  - `int atb_get_trial_days_remaining(void)` -> int
  - `void atb_purchase(void (*callback)(int result, const char* error))`
  - `void atb_restore(void (*callback)(int result, const char* error))`
  - `void atb_refresh(void (*callback)(int result))`
  - `void atb_free_string(char* ptr)`

- [ ] **Step 1: Write unit tests for LicenseChecker**

Create `swift/ATBLicenseKit/Tests/ATBLicenseKitTests/LicenseCheckerTests.swift`:
```swift
import XCTest
@testable import ATBLicenseKit

final class LicenseCheckerTests: XCTestCase {
    override func setUp() {
        super.setUp()
        KeychainStore.shared.clearForTesting()
    }

    override func tearDown() {
        KeychainStore.shared.clearForTesting()
        super.tearDown()
    }

    func testStatusWhenLicensed() {
        _ = KeychainStore.shared.writeLicensed(true)
        let checker = LicenseChecker(productID: "com.aitobox.atbcmder.lifetime", trialDays: 90)
        XCTAssertEqual(checker.checkStatusSynchronous(), 3) // LICENSED
    }

    func testStatusWhenActiveTrial() {
        let installDate = Date().addingTimeInterval(-86400 * 10) // 10 days ago
        _ = KeychainStore.shared.writeInstallDate(installDate)
        let checker = LicenseChecker(productID: "com.aitobox.atbcmder.lifetime", trialDays: 90)
        XCTAssertEqual(checker.checkStatusSynchronous(), 1) // TRIAL_ACTIVE
        XCTAssertEqual(checker.getTrialDaysRemaining(), 80)
    }

    func testStatusWhenExpiredTrial() {
        let installDate = Date().addingTimeInterval(-86400 * 95) // 95 days ago
        _ = KeychainStore.shared.writeInstallDate(installDate)
        let checker = LicenseChecker(productID: "com.aitobox.atbcmder.lifetime", trialDays: 90)
        XCTAssertEqual(checker.checkStatusSynchronous(), 2) // TRIAL_EXPIRED
        XCTAssertEqual(checker.getTrialDaysRemaining(), 0)
    }
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd swift/ATBLicenseKit && swift test`
Expected: FAIL due to missing `LicenseChecker`.

- [ ] **Step 3: Implement LicenseChecker and LicenseBridge**

Create `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift`:
```swift
import Foundation
import StoreKit

public final class LicenseChecker {
    public static let shared = LicenseChecker(
        productID: "com.aitobox.atbcmder.lifetime",
        trialDays: 90
    )

    private let productID: String
    private let trialDays: Int
    private let keychain = KeychainStore.shared

    public init(productID: String, trialDays: Int) {
        self.productID = productID
        self.trialDays = trialDays
    }

    public func checkStatusSynchronous() -> Int32 {
        if keychain.readLicensed() {
            return 3 // LICENSED
        }

        guard let installDate = keychain.readInstallDate() else {
            return 0 // UNKNOWN (need receipt verification or first run initialization)
        }

        let elapsedSeconds = Date().timeIntervalSince(installDate)
        let totalTrialSeconds = Double(trialDays) * 86400.0

        if elapsedSeconds < totalTrialSeconds {
            return 1 // TRIAL_ACTIVE
        } else {
            return 2 // TRIAL_EXPIRED
        }
    }

    public func getTrialDaysRemaining() -> Int32 {
        guard let installDate = keychain.readInstallDate() else { return Int32(trialDays) }
        let elapsedDays = Int(Date().timeIntervalSince(installDate) / 86400.0)
        let remaining = trialDays - elapsedDays
        return Int32(max(0, remaining))
    }

    @MainActor
    public func purchase(completion: @escaping (Bool, String?) -> Void) {
        Task {
            do {
                let products = try await Product.products(for: [productID])
                guard let product = products.first else {
                    completion(false, "Product not found in App Store")
                    return
                }

                let result = try await product.purchase()
                switch result {
                case .success(let verification):
                    switch verification {
                    case .verified(let transaction):
                        _ = keychain.writeLicensed(true)
                        await transaction.finish()
                        completion(true, nil)
                    case .unverified(_, let error):
                        completion(false, "Transaction verification failed: \(error.localizedDescription)")
                    }
                case .userCancelled:
                    completion(false, "User cancelled")
                case .pending:
                    completion(false, "Purchase pending authorization")
                @unknown default:
                    completion(false, "Unknown purchase status")
                }
            } catch {
                completion(false, error.localizedDescription)
            }
        }
    }

    @MainActor
    public func restore(completion: @escaping (Bool, String?) -> Void) {
        Task {
            do {
                try await AppStore.sync()
                var hasActive = false
                for await result in Transaction.currentEntitlements {
                    if case .verified(let transaction) = result {
                        if transaction.productID == productID && transaction.revocationDate == nil {
                            hasActive = true
                            break
                        }
                    }
                }

                if hasActive {
                    _ = keychain.writeLicensed(true)
                    completion(true, nil)
                } else {
                    completion(false, "No purchases found to restore")
                }
            } catch {
                completion(false, error.localizedDescription)
            }
        }
    }

    @MainActor
    public func refresh(completion: @escaping (Int32) -> Void) {
        Task {
            // Check entitlements first
            for await result in Transaction.currentEntitlements {
                if case .verified(let transaction) = result {
                    if transaction.productID == productID && transaction.revocationDate == nil {
                        _ = keychain.writeLicensed(true)
                        completion(3) // LICENSED
                        return
                    }
                }
            }

            // If install date is not recorded, initialize it
            if keychain.readInstallDate() == nil {
                // If App Store provides an original purchase date for app, use that; else now
                _ = keychain.writeInstallDate(Date())
            }

            completion(checkStatusSynchronous())
        }
    }
}
```

Create `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseBridge.swift`:
```swift
import Foundation

public typealias ATBResultCallback = @convention(c) (Int32, UnsafePointer<CChar>?) -> Void
public typealias ATBRefreshCallback = @convention(c) (Int32) -> Void

@_cdecl("atb_check_license")
public func atb_check_license() -> Int32 {
    return LicenseChecker.shared.checkStatusSynchronous()
}

@_cdecl("atb_get_trial_days_remaining")
public func atb_get_trial_days_remaining() -> Int32 {
    return LicenseChecker.shared.getTrialDaysRemaining()
}

@_cdecl("atb_purchase")
public func atb_purchase(callback: @escaping ATBResultCallback) {
    DispatchQueue.main.async {
        LicenseChecker.shared.purchase { success, errorMsg in
            if let errorMsg = errorMsg {
                errorMsg.withCString { cstr in
                    callback(success ? 1 : 0, cstr)
                }
            } else {
                callback(success ? 1 : 0, nil)
            }
        }
    }
}

@_cdecl("atb_restore")
public func atb_restore(callback: @escaping ATBResultCallback) {
    DispatchQueue.main.async {
        LicenseChecker.shared.restore { success, errorMsg in
            if let errorMsg = errorMsg {
                errorMsg.withCString { cstr in
                    callback(success ? 1 : 0, cstr)
                }
            } else {
                callback(success ? 1 : 0, nil)
            }
        }
    }
}

@_cdecl("atb_refresh")
public func atb_refresh(callback: @escaping ATBRefreshCallback) {
    DispatchQueue.main.async {
        LicenseChecker.shared.refresh { status in
            callback(status)
        }
    }
}

@_cdecl("atb_free_string")
public func atb_free_string(ptr: UnsafeMutablePointer<CChar>?) {
    guard let ptr = ptr else { return }
    free(ptr)
}
```

- [ ] **Step 4: Run test to verify it passes and build dylib**

Run: `cd swift/ATBLicenseKit && swift test`
Expected: PASS
Run: `./swift/build.sh`
Expected: PASS, produces `swift/build/libATBLicenseKit.dylib`

- [ ] **Step 5: Commit**

```bash
git add swift/ATBLicenseKit/Sources swift/ATBLicenseKit/Tests
git commit -m "feat(license): implement StoreKit 2 LicenseChecker and C ABI export"
```

---

### Task 3: Python LicenseService Core & Tests

**Files:**
- Create: `src/atbcmder/core/license_service.py`
- Create: `tests/test_license_service.py`

**Interfaces:**
- Consumes: `libATBLicenseKit.dylib` via `ctypes` (or fallback).
- Produces: `LicenseService` (QObject singleton):
  - `LicenseState(IntEnum)`: `UNKNOWN=0, TRIAL_ACTIVE=1, TRIAL_EXPIRED=2, LICENSED=3`
  - `get_license_service() -> LicenseService`
  - Signals: `state_changed = Signal(LicenseState)`
  - Methods: `check() -> LicenseState`, `days_remaining() -> int`, `purchase(callback)`, `restore(callback)`, `refresh()`

- [ ] **Step 1: Write failing test for LicenseService**

Create `tests/test_license_service.py`:
```python
import os
import pytest
from atbcmder.core.license_service import LicenseService, LicenseState, get_license_service

def test_license_state_enum():
    assert LicenseState.UNKNOWN == 0
    assert LicenseState.TRIAL_ACTIVE == 1
    assert LicenseState.TRIAL_EXPIRED == 2
    assert LicenseState.LICENSED == 3

def test_mock_environment_state(monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    service = LicenseService(dylib_path=None)
    state = service.check()
    assert state == LicenseState.LICENSED
    assert service.current_state == LicenseState.LICENSED

def test_mock_trial_active(monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "45")
    service = LicenseService(dylib_path=None)
    state = service.check()
    assert state == LicenseState.TRIAL_ACTIVE
    assert service.days_remaining() == 45

def test_mock_trial_expired(monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    service = LicenseService(dylib_path=None)
    state = service.check()
    assert state == LicenseState.TRIAL_EXPIRED
    assert service.days_remaining() == 0

def test_fallback_when_no_dylib():
    # Without mock env and without dylib, should fallback gracefully to TRIAL_ACTIVE
    if "ATB_LICENSE_MOCK" in os.environ:
        del os.environ["ATB_LICENSE_MOCK"]
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    state = service.check()
    assert state == LicenseState.TRIAL_ACTIVE

def test_singleton_accessor():
    s1 = get_license_service()
    s2 = get_license_service()
    assert s1 is s2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_license_service.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.core.license_service'`

- [ ] **Step 3: Implement LicenseService**

Create `src/atbcmder/core/license_service.py`:
```python
"""
License and In-App Purchase service for ATBCmder.

Interacts with native ATBLicenseKit.dylib on macOS via ctypes.
Provides trial countdown, state tracking, and purchase triggers.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from enum import IntEnum
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot

logger = logging.getLogger(__name__)


class LicenseState(IntEnum):
    UNKNOWN = 0
    TRIAL_ACTIVE = 1
    TRIAL_EXPIRED = 2
    LICENSED = 3


# C callback types
C_RESULT_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_int32, ctypes.c_char_p)
C_REFRESH_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_int32)


class LicenseService(QObject):
    """Singleton service managing application licensing and trial period."""

    state_changed = Signal(object)  # LicenseState

    def __init__(self, dylib_path: str | None = None) -> None:
        super().__init__()
        self._current_state = LicenseState.UNKNOWN
        self._days_remaining = 90
        self._lib: ctypes.CDLL | None = None
        self._c_callbacks: list[object] = []  # Keep references to prevent GC

        self._init_dylib(dylib_path)

    def _find_dylib(self) -> str | None:
        # Check bundled App framework path
        main_bundle = Path(sys.executable).parent.parent / "Frameworks" / "libATBLicenseKit.dylib"
        if main_bundle.exists():
            return str(main_bundle)

        # Check repository build path
        repo_build = Path(__file__).resolve().parents[3] / "swift" / "build" / "libATBLicenseKit.dylib"
        if repo_build.exists():
            return str(repo_build)

        return None

    def _init_dylib(self, custom_path: str | None = None) -> None:
        if sys.platform != "darwin":
            logger.info("Non-macOS platform; license manager in fallback mode.")
            return

        target_path = custom_path or self._find_dylib()
        if not target_path or not os.path.exists(target_path):
            logger.warning("ATBLicenseKit.dylib not found. Falling back to default trial mode.")
            return

        try:
            lib = ctypes.CDLL(target_path)
            # Setup signatures
            lib.atb_check_license.restype = ctypes.c_int32
            lib.atb_check_license.argtypes = []

            lib.atb_get_trial_days_remaining.restype = ctypes.c_int32
            lib.atb_get_trial_days_remaining.argtypes = []

            lib.atb_purchase.restype = None
            lib.atb_purchase.argtypes = [C_RESULT_CALLBACK]

            lib.atb_restore.restype = None
            lib.atb_restore.argtypes = [C_RESULT_CALLBACK]

            lib.atb_refresh.restype = None
            lib.atb_refresh.argtypes = [C_REFRESH_CALLBACK]

            self._lib = lib
            logger.info("Loaded ATBLicenseKit.dylib successfully.")
        except Exception as e:
            logger.error("Failed to load ATBLicenseKit.dylib: %s", e)
            self._lib = None

    @property
    def current_state(self) -> LicenseState:
        return self._current_state

    def days_remaining(self) -> int:
        return self._days_remaining

    def check(self) -> LicenseState:
        # 1. Check environment variable mock (for testing/CI)
        mock_env = os.environ.get("ATB_LICENSE_MOCK")
        if mock_env:
            try:
                state = LicenseState[mock_env.upper()]
                self._current_state = state
                days_mock = os.environ.get("ATB_TRIAL_DAYS_MOCK")
                if days_mock and days_mock.isdigit():
                    self._days_remaining = int(days_mock)
                elif state == LicenseState.TRIAL_EXPIRED:
                    self._days_remaining = 0
                return state
            except KeyError:
                pass

        # 2. Check native dylib
        if self._lib:
            try:
                raw_state = self._lib.atb_check_license()
                self._current_state = LicenseState(raw_state)
                self._days_remaining = self._lib.atb_get_trial_days_remaining()
                return self._current_state
            except Exception as e:
                logger.error("Error invoking atb_check_license: %s", e)

        # 3. Fallback: Active trial with 90 days
        self._current_state = LicenseState.TRIAL_ACTIVE
        self._days_remaining = 90
        return self._current_state

    def purchase(self, on_complete: Callable[[bool, str | None], None] | None = None) -> None:
        if not self._lib:
            if on_complete:
                on_complete(False, "StoreKit unavailable in this environment")
            return

        def py_callback(success: int, error_ptr: bytes | None) -> None:
            is_ok = bool(success)
            err_msg = error_ptr.decode("utf-8") if error_ptr else None
            if is_ok:
                self._current_state = LicenseState.LICENSED
                self.state_changed.emit(self._current_state)
            if on_complete:
                on_complete(is_ok, err_msg)

        c_cb = C_RESULT_CALLBACK(py_callback)
        self._c_callbacks.append(c_cb)
        self._lib.atb_purchase(c_cb)

    def restore(self, on_complete: Callable[[bool, str | None], None] | None = None) -> None:
        if not self._lib:
            if on_complete:
                on_complete(False, "StoreKit unavailable in this environment")
            return

        def py_callback(success: int, error_ptr: bytes | None) -> None:
            is_ok = bool(success)
            err_msg = error_ptr.decode("utf-8") if error_ptr else None
            if is_ok:
                self._current_state = LicenseState.LICENSED
                self.state_changed.emit(self._current_state)
            if on_complete:
                on_complete(is_ok, err_msg)

        c_cb = C_RESULT_CALLBACK(py_callback)
        self._c_callbacks.append(c_cb)
        self._lib.atb_restore(c_cb)

    def refresh(self) -> None:
        if not self._lib:
            return

        def py_refresh(raw_state: int) -> None:
            new_state = LicenseState(raw_state)
            if new_state != self._current_state:
                self._current_state = new_state
                self._days_remaining = self._lib.atb_get_trial_days_remaining() if self._lib else 0
                self.state_changed.emit(self._current_state)

        c_cb = C_REFRESH_CALLBACK(py_refresh)
        self._c_callbacks.append(c_cb)
        self._lib.atb_refresh(c_cb)


_instance: LicenseService | None = None


def get_license_service() -> LicenseService:
    global _instance
    if _instance is None:
        _instance = LicenseService()
    return _instance
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_license_service.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/license_service.py tests/test_license_service.py
git commit -m "feat(license): add Python LicenseService core and tests"
```

---

### Task 4: PaywallDialog and Status Bar Badge UI

**Files:**
- Create: `src/atbcmder/ui/paywall_dialog.py`
- Create: `tests/test_paywall_dialog.py`
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `LicenseService`, `LicenseState`.
- Produces:
  - `PaywallDialog(QDialog)`
  - Status bar badge widget integrated into `MainWindow`.

- [ ] **Step 1: Write failing test for PaywallDialog**

Create `tests/test_paywall_dialog.py`:
```python
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.paywall_dialog import PaywallDialog
from atbcmder.core.license_service import LicenseService, LicenseState

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if not app:
        app = QApplication([])
    return app

def test_paywall_dialog_creation(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    assert dialog.windowTitle() != ""
    assert dialog.purchase_button is not None
    assert dialog.restore_button is not None
    assert dialog.later_button is not None

def test_paywall_shows_active_trial_info(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "25")
    dialog = PaywallDialog()
    assert "25" in dialog.info_label.text()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_paywall_dialog.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.ui.paywall_dialog'`

- [ ] **Step 3: Implement PaywallDialog**

Create `src/atbcmder/ui/paywall_dialog.py`:
```python
"""
Paywall and License Purchase Dialog for ATBCmder.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QProgressBar,
    QWidget,
)
from ..core import i18n
from ..core.license_service import get_license_service, LicenseState


class PaywallDialog(QDialog):
    """Presents license purchase, restoration, and trial countdown options."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = get_license_service()
        self.setWindowTitle(i18n.tr("Upgrade to ATBCmder Pro"))
        self.setFixedWidth(460)
        self.setWindowModality(Qt.NonModal)

        self._init_ui()
        self.service.state_changed.connect(self._on_state_changed)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Header Icon & Title
        title_label = QLabel(i18n.tr("🎉 Support ATBCmder Development"))
        title_font = title_label.font()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        # Message Body
        state = self.service.check()
        if state == LicenseState.TRIAL_ACTIVE:
            days = self.service.days_remaining()
            info_text = i18n.tr(
                "You are currently in your 90-day free trial period (%d days remaining).\n"
                "Unlock lifetime access now to support ongoing updates!"
            ) % days
        else:
            info_text = i18n.tr(
                "Your 90-day free trial has expired.\n"
                "All features remain fully functional, but your support allows us to continue building ATBCmder!"
            )

        self.info_label = QLabel(info_text)
        self.info_label.setWordWrap(True)
        self.info_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.info_label)

        # Price Box
        price_box = QWidget()
        price_box.setStyleSheet(
            "background-color: palette(alternate-base); border-radius: 8px; padding: 12px;"
        )
        price_layout = QVBoxLayout(price_box)
        price_title = QLabel(i18n.tr("Lifetime License — One-time Purchase"))
        price_title.setAlignment(Qt.AlignCenter)
        font = price_title.font()
        font.setBold(True)
        price_title.setFont(font)
        price_desc = QLabel(i18n.tr("Valid for all your Mac devices on the same Apple ID"))
        price_desc.setAlignment(Qt.AlignCenter)
        price_layout.addWidget(price_title)
        price_layout.addWidget(price_desc)
        layout.addWidget(price_box)

        # Error / Status Label
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #d9534f;")
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setVisible(False)
        layout.addWidget(self.status_label)

        # Progress bar (hidden by default)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)  # indeterminate spinner
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        # Action Buttons
        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)

        self.later_button = QPushButton(i18n.tr("Maybe Later"))
        self.later_button.clicked.connect(self.reject)

        self.restore_button = QPushButton(i18n.tr("Restore Purchases"))
        self.restore_button.clicked.connect(self._on_restore)

        self.purchase_button = QPushButton(i18n.tr("Buy Lifetime License"))
        self.purchase_button.setDefault(True)
        self.purchase_button.setStyleSheet(
            "QPushButton { background-color: #007aff; color: white; border-radius: 4px; padding: 6px 12px; font-weight: bold; }"
            "QPushButton:hover { background-color: #0062cc; }"
        )
        self.purchase_button.clicked.connect(self._on_purchase)

        button_layout.addWidget(self.later_button)
        button_layout.addStretch()
        button_layout.addWidget(self.restore_button)
        button_layout.addWidget(self.purchase_button)

        layout.addLayout(button_layout)

    def _set_loading(self, loading: bool) -> None:
        self.purchase_button.setEnabled(not loading)
        self.restore_button.setEnabled(not loading)
        self.later_button.setEnabled(not loading)
        self.progress_bar.setVisible(loading)
        if loading:
            self.status_label.setVisible(False)

    def _on_purchase(self) -> None:
        self._set_loading(True)
        self.service.purchase(self._on_purchase_complete)

    def _on_restore(self) -> None:
        self._set_loading(True)
        self.service.restore(self._on_purchase_complete)

    def _on_purchase_complete(self, success: bool, error_msg: str | None) -> None:
        self._set_loading(False)
        if success:
            self.accept()
        else:
            self.status_label.setText(error_msg or i18n.tr("Operation failed. Please try again."))
            self.status_label.setVisible(True)

    def _on_state_changed(self, state: LicenseState) -> None:
        if state == LicenseState.LICENSED:
            self.accept()
```

- [ ] **Step 4: Integrate License Badge in MainWindow**

Modify `src/atbcmder/ui/main_window.py`:
In `_init_status_bar` or right after setting up status bar:
Add a clickable `QLabel` on the right side of status bar:
```python
        # Setup license status badge
        self._license_badge = QLabel()
        self._license_badge.setCursor(Qt.PointingHandCursor)
        self._license_badge.mousePressEvent = lambda e: self._open_paywall_dialog()
        self.statusBar().addPermanentWidget(self._license_badge)

        from ..core.license_service import get_license_service, LicenseState
        self._license_svc = get_license_service()
        self._license_svc.state_changed.connect(self._update_license_badge)
        self._update_license_badge(self._license_svc.check())
```
Add helper methods:
```python
    def _open_paywall_dialog(self) -> None:
        from .paywall_dialog import PaywallDialog
        dlg = PaywallDialog(self)
        dlg.exec()

    def _update_license_badge(self, state: LicenseState) -> None:
        from ..core import i18n
        if state == LicenseState.TRIAL_ACTIVE:
            days = self._license_svc.days_remaining()
            self._license_badge.setText(f" 🟡 {i18n.tr('Trial: %d days') % days} ")
            self._license_badge.setVisible(True)
        elif state == LicenseState.TRIAL_EXPIRED:
            self._license_badge.setText(f" 🔴 {i18n.tr('Trial Expired - Buy Pro')} ")
            self._license_badge.setVisible(True)
        else:
            self._license_badge.setVisible(False)
```

- [ ] **Step 5: Run tests to verify**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_paywall_dialog.py`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/atbcmder/ui/paywall_dialog.py tests/test_paywall_dialog.py src/atbcmder/ui/main_window.py
git commit -m "feat(ui): add PaywallDialog and status bar license badge"
```

---

### Task 5: Launch Interception in Application Entrypoint

**Files:**
- Modify: `src/atbcmder/main.py`
- Test: Manual check + verify existing tests pass

**Interfaces:**
- Consumes: `LicenseService.check()`, `PaywallDialog`.
- Produces: Prompt on launch if trial is expired.

- [ ] **Step 1: Update main.py to check license and show prompt on launch**

In `src/atbcmder/main.py`:
In the startup sequence right after `main_win.show()`:
```python
    # Check license state and trigger launch reminder if expired
    from .core.license_service import get_license_service, LicenseState
    lic_svc = get_license_service()
    current_state = lic_svc.check()

    if current_state == LicenseState.TRIAL_EXPIRED:
        def _show_paywall() -> None:
            from .ui.paywall_dialog import PaywallDialog
            dlg = PaywallDialog(main_win)
            dlg.show()

        QTimer.singleShot(600, _show_paywall)
    elif current_state == LicenseState.UNKNOWN:
        lic_svc.refresh()
```

- [ ] **Step 2: Run all test suite to ensure no regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_license_service.py tests/test_paywall_dialog.py`
Expected: PASS

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/main.py
git commit -m "feat(app): add launch license check and expired trial paywall prompt"
```

---

### Task 6: Build Script, Documentation, and Sandbox Config

**Files:**
- Create: `swift/ATBLicenseKit/ATBLicenseKit.storekit`
- Modify: `BUILD.md`
- Test: Full build and packaging dry-run

- [ ] **Step 1: Create local StoreKit Configuration file**

Create `swift/ATBLicenseKit/ATBLicenseKit.storekit` with non-consumable product `com.aitobox.atbcmder.lifetime`.

- [ ] **Step 2: Update BUILD.md with Swift compile instructions**

Add section in `BUILD.md` describing how `swift/build.sh` produces `libATBLicenseKit.dylib` and how the packaging script copies it to `.app/Contents/Frameworks/`.

- [ ] **Step 3: Run full pytest suite**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/`
Expected: All existing tests pass.

- [ ] **Step 4: Commit**

```bash
git add swift/ATBLicenseKit/ATBLicenseKit.storekit BUILD.md
git commit -m "docs(build): add StoreKit config and build instructions"
```
