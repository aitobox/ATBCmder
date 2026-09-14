import Foundation

public typealias ATBResultCallback = @convention(c) (Int32, Int32) -> Void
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
        LicenseChecker.shared.purchase { success, errorCode in
            callback(success ? 1 : 0, errorCode)
        }
    }
}

@_cdecl("atb_restore")
public func atb_restore(callback: @escaping ATBResultCallback) {
    DispatchQueue.main.async {
        LicenseChecker.shared.restore { success, errorCode in
            callback(success ? 1 : 0, errorCode)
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
