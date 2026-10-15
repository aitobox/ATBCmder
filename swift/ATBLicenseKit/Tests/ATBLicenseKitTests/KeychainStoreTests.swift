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
        XCTAssertTrue(KeychainStore.shared.writeLicensed(false))
        XCTAssertFalse(KeychainStore.shared.readLicensed())
    }

    func testClearForTestingClearsAllKeys() {
        XCTAssertTrue(KeychainStore.shared.writeInstallDate(Date()))
        XCTAssertTrue(KeychainStore.shared.writeLicensed(true))
        XCTAssertNotNil(KeychainStore.shared.readInstallDate())
        XCTAssertTrue(KeychainStore.shared.readLicensed())

        KeychainStore.shared.clearForTesting()

        XCTAssertNil(KeychainStore.shared.readInstallDate())
        XCTAssertFalse(KeychainStore.shared.readLicensed())
    }

    private func injectRawKeychainString(key: String, value: String) {
        let service = "com.aitobox.atbcmder.license"
        let deleteQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key
        ]
        SecItemDelete(deleteQuery as CFDictionary)

        let addQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
            kSecValueData as String: value.data(using: .utf8)!,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock,
            kSecAttrSynchronizable as String: kCFBooleanFalse!
        ]
        _ = SecItemAdd(addQuery as CFDictionary, nil)
    }

    private func readRawKeychainString(key: String) -> String? {
        let service = "com.aitobox.atbcmder.license"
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

    func testLegacyMigrationRetainsDualBackup() {
        let oldDateStr = "2026-01-01T00:00:00.000Z"
        injectRawKeychainString(key: "com.aitobox.atbcmder.install_date", value: oldDateStr)
        // Also simulate an active license saved under legacy key
        KeychainStore.shared.clearForTesting()
        injectRawKeychainString(key: "com.aitobox.atbcmder.install_date", value: oldDateStr)
        _ = KeychainStore.shared.writeLicensed(true) // writes to unified and syncs to legacy

        // Clear in-memory cache to force read
        KeychainStore.shared.clearForTesting()
        // Inject legacy keys only (simulating an old user who has never run unified version)
        injectRawKeychainString(key: "com.aitobox.atbcmder.install_date", value: oldDateStr)
        injectRawKeychainString(key: "com.aitobox.atbcmder.licensed", value: "1")

        // 1. Reading licensed state should succeed seamlessly
        XCTAssertTrue(KeychainStore.shared.readLicensed())

        // 2. Reading install date should return the legacy date
        XCTAssertNotNil(KeychainStore.shared.readInstallDate())

        // 3. Unified record must have been created
        let unifiedStr = readRawKeychainString(key: "com.aitobox.atbcmder.license_data")
        XCTAssertNotNil(unifiedStr)

        // 4. Crucial: Legacy keys must NOT have been deleted (retained as backup)
        XCTAssertNotNil(readRawKeychainString(key: "com.aitobox.atbcmder.install_date"))
        XCTAssertNotNil(readRawKeychainString(key: "com.aitobox.atbcmder.licensed"))
    }

    func testLegacyOneSignatureAutoUpgradesToHMAC() {
        KeychainStore.shared.clearForTesting()
        // Legacy user with "1" in legacy key
        injectRawKeychainString(key: "com.aitobox.atbcmder.licensed", value: "1")

        // Reading should evaluate to true
        XCTAssertTrue(KeychainStore.shared.readLicensed())

        // Unified record should now contain upgraded HMAC signature (length 64)
        let unifiedStr = readRawKeychainString(key: "com.aitobox.atbcmder.license_data")
        XCTAssertNotNil(unifiedStr)
        XCTAssertFalse(unifiedStr!.contains("\"license_signature\":\"1\""))
    }

    func testUnifiedRecordMissingLicenseRecoversFromLegacyKey() {
        KeychainStore.shared.clearForTesting()
        // Suppose unified record exists but was from trial (only install_date)
        let trialUnified = "{\"install_date\":\"2026-05-01T00:00:00.000Z\"}"
        injectRawKeychainString(key: "com.aitobox.atbcmder.license_data", value: trialUnified)
        // But user had bought license previously in legacy key
        injectRawKeychainString(key: "com.aitobox.atbcmder.licensed", value: "1")

        // Must recover license without losing it!
        XCTAssertTrue(KeychainStore.shared.readLicensed())

        // Unified record should now be merged with license_signature
        let updatedUnified = readRawKeychainString(key: "com.aitobox.atbcmder.license_data")
        XCTAssertTrue(updatedUnified!.contains("license_signature"))
    }
}

