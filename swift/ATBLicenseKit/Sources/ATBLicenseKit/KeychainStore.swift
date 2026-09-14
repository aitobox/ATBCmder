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

        deleteString(key: key)

        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock,
            kSecAttrSynchronizable as String: kCFBooleanFalse!
        ]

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
        deleteString(key: installDateKey)
        deleteString(key: licensedKey)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service
        ]
        SecItemDelete(query as CFDictionary)
    }
}
