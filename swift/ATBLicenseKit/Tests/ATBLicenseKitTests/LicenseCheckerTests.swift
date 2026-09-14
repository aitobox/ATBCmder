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

    func testStatusWhenUnknown() {
        // No install date and not licensed
        let checker = LicenseChecker(productID: "com.aitobox.atbcmder.lifetime", trialDays: 90)
        XCTAssertEqual(checker.checkStatusSynchronous(), 0) // UNKNOWN
        XCTAssertEqual(checker.getTrialDaysRemaining(), 90)
    }

    func testStatusLicensedOverridesTrial() {
        // Even if trial is expired, licensed state takes precedence
        let installDate = Date().addingTimeInterval(-86400 * 100)
        _ = KeychainStore.shared.writeInstallDate(installDate)
        _ = KeychainStore.shared.writeLicensed(true)
        let checker = LicenseChecker(productID: "com.aitobox.atbcmder.lifetime", trialDays: 90)
        XCTAssertEqual(checker.checkStatusSynchronous(), 3) // LICENSED
    }

    func testBridgeFunctions() {
        XCTAssertEqual(atb_check_license(), 0) // UNKNOWN initially
        XCTAssertEqual(atb_get_trial_days_remaining(), 90)

        _ = KeychainStore.shared.writeLicensed(true)
        XCTAssertEqual(atb_check_license(), 3) // LICENSED

        // Test atb_free_string with nil and allocated pointer
        atb_free_string(ptr: nil)
        let str = strdup("test")
        atb_free_string(ptr: str)
    }
}
