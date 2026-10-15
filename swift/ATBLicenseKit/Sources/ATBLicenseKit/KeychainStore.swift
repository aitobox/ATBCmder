import Foundation
import Security
import IOKit
import CryptoKit

public final class KeychainStore {
    public static let shared = KeychainStore()

    private let service = "com.aitobox.atbcmder.license"
    private let unifiedLicenseKey = "com.aitobox.atbcmder.license_data"
    private let installDateKey = "com.aitobox.atbcmder.install_date"
    private let licensedKey = "com.aitobox.atbcmder.licensed"

    private var cachedRecord: [String: String]? = nil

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

    private func readUnifiedRecord() -> [String: String]? {
        if let cached = cachedRecord {
            return cached
        }
        var currentRecord: [String: String]? = nil
        if let jsonString = readString(key: unifiedLicenseKey),
           let data = jsonString.data(using: .utf8),
           let dict = try? JSONSerialization.jsonObject(with: data) as? [String: String] {
            currentRecord = dict
        }

        // Secondary defense: Check legacy keys for backup/recovery or migration
        var needSave = false
        var working = currentRecord ?? [:]

        // If license_signature is missing or not matching current HMAC / legacy "1", probe legacy key
        let currentSig = generateLicenseSignature()
        let hasValidSig = (working["license_signature"] == currentSig || working["license_signature"] == "1")

        if !hasValidSig {
            if let oldLicensed = readString(key: licensedKey) {
                if oldLicensed == currentSig || oldLicensed == "1" {
                    working["license_signature"] = currentSig
                    needSave = true
                }
            }
        } else if working["license_signature"] == "1" {
            // Auto-upgrade legacy "1" to current HMAC signature
            working["license_signature"] = currentSig
            needSave = true
        }

        // Check install_date if missing
        if working["install_date"] == nil {
            if let oldDate = readString(key: installDateKey) {
                working["install_date"] = oldDate
                needSave = true
            }
        }

        if needSave || currentRecord == nil {
            if !working.isEmpty {
                _ = saveUnifiedRecord(working)
                // Note: We deliberately KEEP legacy keys (installDateKey, licensedKey) intact
                // as a permanent secondary disaster-recovery backup for paid users.
                cachedRecord = working
                return working
            }
        }

        if let rec = currentRecord {
            cachedRecord = rec
            return rec
        }
        return nil
    }

    private func saveUnifiedRecord(_ dict: [String: String]) -> Bool {
        guard let data = try? JSONSerialization.data(withJSONObject: dict),
              let jsonString = String(data: data, encoding: .utf8)
        else {
            return false
        }
        let success = saveString(key: unifiedLicenseKey, value: jsonString)
        if success {
            cachedRecord = dict
        }
        return success
    }

    public func readInstallDate() -> Date? {
        guard let record = readUnifiedRecord(),
              let string = record["install_date"]
        else { return nil }
        return isoFormatter.date(from: string)
    }

    public func writeInstallDate(_ date: Date) -> Bool {
        if readInstallDate() != nil {
            return false // Write-once protection
        }
        var record = readUnifiedRecord() ?? [:]
        let dateString = isoFormatter.string(from: date)
        record["install_date"] = dateString
        return saveUnifiedRecord(record)
    }

    public func readLicensed() -> Bool {
        guard let record = readUnifiedRecord() else {
            // Extra fallback check directly against legacy key
            let currentSig = generateLicenseSignature()
            if let old = readString(key: licensedKey), (old == currentSig || old == "1") {
                _ = writeLicensed(true)
                return true
            }
            return false
        }
        let currentSig = generateLicenseSignature()
        if record["license_signature"] == currentSig {
            return true
        }
        if record["license_signature"] == "1" {
            _ = writeLicensed(true)
            return true
        }
        // Extra fallback: check legacy key
        if let old = readString(key: licensedKey), (old == currentSig || old == "1") {
            _ = writeLicensed(true)
            return true
        }
        return false
    }

    public func writeLicensed(_ licensed: Bool) -> Bool {
        var record = readUnifiedRecord() ?? [:]
        let value = licensed ? generateLicenseSignature() : "0"
        record["license_signature"] = value
        let success = saveUnifiedRecord(record)
        // Also sync to legacy licensedKey as a persistent backup
        _ = saveString(key: licensedKey, value: value)
        return success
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
        cachedRecord = nil
        deleteString(key: unifiedLicenseKey)
        deleteString(key: installDateKey)
        deleteString(key: licensedKey)
    }
}
