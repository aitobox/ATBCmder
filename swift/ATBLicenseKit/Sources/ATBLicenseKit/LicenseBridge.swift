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
