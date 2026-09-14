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
}
