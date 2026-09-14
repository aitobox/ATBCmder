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
