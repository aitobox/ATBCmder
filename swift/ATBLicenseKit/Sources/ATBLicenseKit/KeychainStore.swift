import Foundation
import Security
import IOKit
import CryptoKit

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

    private func hardwareUUID() -> String {
        let service = IOServiceGetMatchingService(kIOMainPortDefault, 
            IOServiceMatching("IOPlatformExpertDevice"))
        defer { IOObjectRelease(service) }
        guard let uuidData = IORegistryEntryCreateCFProperty(service, 
            "IOPlatformUUID" as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue() as? String
        else { return "unknown" }
        return uuidData
    }

    private func generateLicenseSignature() -> String {
        let key = SymmetricKey(data: Data("atb_licensed".utf8))
        let hmac = HMAC<SHA256>.authenticationCode(for: Data((hardwareUUID() + "atb_licensed").utf8), using: key)
        return Data(hmac).map { String(format: "%02hhx", $0) }.joined()
    }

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
        return readString(key: licensedKey) == generateLicenseSignature()
    }

    public func writeLicensed(_ licensed: Bool) -> Bool {
        let value = licensed ? generateLicenseSignature() : "0"
        return saveString(key: licensedKey, value: value)
    }

    private func deleteString(key: String) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key
        ]
        SecItemDelete(query as CFDictionary)
    }

    private func saveString(key: String, value: String) -> Bool {
        guard let data = value.data(using: .utf8) else { return false }

        // Try to update the existing item first.
        // This preserves the user's "Always Allow" ACL on the keychain entry.
        // The old delete-then-add pattern destroyed the ACL every time,
        // causing macOS to re-prompt for keychain access on each app launch.
        let searchQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key
        ]

        let updateAttrs: [String: Any] = [
            kSecValueData as String: data
        ]

        let updateStatus = SecItemUpdate(searchQuery as CFDictionary,
                                         updateAttrs as CFDictionary)

        if updateStatus == errSecSuccess {
            return true
        }

        if updateStatus == errSecItemNotFound {
            // Item doesn't exist yet — create it for the first time.
            let addQuery: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: service,
                kSecAttrAccount as String: key,
                kSecValueData as String: data,
                kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock,
                kSecAttrSynchronizable as String: kCFBooleanFalse!
            ]
            return SecItemAdd(addQuery as CFDictionary, nil) == errSecSuccess
        }

        return false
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
        deleteString(key: installDateKey)
        deleteString(key: licensedKey)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service
        ]
        SecItemDelete(query as CFDictionary)
    }
}
