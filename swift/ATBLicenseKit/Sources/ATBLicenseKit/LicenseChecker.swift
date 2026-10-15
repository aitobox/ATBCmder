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
    private var updateListenerTask: Task<Void, Never>?

    public init(productID: String, trialDays: Int) {
        self.productID = productID
        self.trialDays = trialDays
        self.updateListenerTask = Task(priority: .background) { [weak self] in
            for await result in Transaction.updates {
                guard let self = self else { break }
                if case .verified(let transaction) = result {
                    if transaction.productID == self.productID {
                        if transaction.revocationDate != nil {
                            _ = self.keychain.writeLicensed(false)
                        } else {
                            _ = self.keychain.writeLicensed(true)
                        }
                        await transaction.finish()
                    }
                }
            }
        }
    }

    deinit {
        updateListenerTask?.cancel()
    }

    /// Count calendar days elapsed between two dates in the user's local timezone.
    /// Uses startOfDay(for:) to align both dates to local midnight, so the counter
    /// decrements whenever the user opens the app on a new calendar day — regardless
    /// of what time of day the app was first installed.
    private func calendarDaysElapsed(from startDate: Date, to endDate: Date) -> Int {
        let calendar = Calendar.current
        let startOfInstallDay = calendar.startOfDay(for: startDate)
        let startOfToday = calendar.startOfDay(for: endDate)
        let components = calendar.dateComponents([.day], from: startOfInstallDay, to: startOfToday)
        return max(0, components.day ?? 0)
    }

    public func checkStatusSynchronous() -> Int32 {
        if keychain.readLicensed() {
            return 3 // LICENSED
        }

        guard let installDate = keychain.readInstallDate() else {
            return 0 // UNKNOWN (need receipt verification or first run initialization)
        }

        let elapsedDays = calendarDaysElapsed(from: installDate, to: Date())
        if elapsedDays < trialDays {
            return 1 // TRIAL_ACTIVE
        } else {
            return 2 // TRIAL_EXPIRED
        }
    }

    public func getTrialDaysRemaining() -> Int32 {
        guard let installDate = keychain.readInstallDate() else { return Int32(trialDays) }
        let elapsedDays = calendarDaysElapsed(from: installDate, to: Date())
        let remaining = trialDays - elapsedDays
        return Int32(max(0, remaining))
    }

    @MainActor
    public func purchase(completion: @escaping (Bool, Int32) -> Void) {
        Task {
            do {
                let products = try await Product.products(for: [productID])
                guard let product = products.first else {
                    completion(false, 2)
                    return
                }

                let result = try await product.purchase()
                switch result {
                case .success(let verification):
                    switch verification {
                    case .verified(let transaction):
                        _ = keychain.writeLicensed(true)
                        await transaction.finish()
                        completion(true, 0)
                    case .unverified(_, _):
                        completion(false, 3)
                    }
                case .userCancelled:
                    completion(false, 1)
                case .pending:
                    completion(false, 3)
                @unknown default:
                    completion(false, 4)
                }
            } catch {
                completion(false, 3)
            }
        }
    }

    @MainActor
    public func restore(completion: @escaping (Bool, Int32) -> Void) {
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
                    completion(true, 0)
                } else {
                    completion(false, 2)
                }
            } catch {
                completion(false, 3)
            }
        }
    }

    @MainActor
    public func refresh(completion: @escaping (Int32) -> Void) {
        Task {
            // Check entitlements first
            var hasActiveEntitlement = false
            var hasRevokedEntitlement = false

            for await result in Transaction.currentEntitlements {
                if case .verified(let transaction) = result {
                    if transaction.productID == productID {
                        if transaction.revocationDate != nil {
                            hasRevokedEntitlement = true
                        } else {
                            hasActiveEntitlement = true
                        }
                    }
                }
            }

            let alreadyLicensed = keychain.readLicensed()
            if hasActiveEntitlement {
                if !alreadyLicensed {
                    _ = keychain.writeLicensed(true)
                }
            } else if hasRevokedEntitlement {
                // Explicitly refunded/revoked by Apple
                if alreadyLicensed {
                    _ = keychain.writeLicensed(false)
                }
            }
            // If neither active nor revoked (e.g. offline, no App Store connection),
            // strictly preserve the existing license in Keychain!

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

            completion(checkStatusSynchronous())
        }
    }
}
